from __future__ import annotations

import asyncio
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

# Best-effort load of a repo-root .env (if present) so the backend can be
# started with `uvicorn` directly without the dev launcher.  Process env wins.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_DOTENV = _REPO_ROOT / ".env"
if _DOTENV.is_file():
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(_DOTENV, override=False)
    except Exception:
        pass

from .api.nim import NimManagedAgentClient, NimConfigError
from .api.mocks import MockBacktestRunner, MockManagedAgentClient
from .api.models import (
    ApprovalDecision,
    ApprovalRequest,
    ApprovalResponse,
    RunEventsResponse,
    RunListResponse,
    RunPipelineAcceptedResponse,
    RunPipelineRequest,
    RunStatusResponse,
    RunSummaryResponse,
)
from .api.state import EventBroker, RunRegistry
from .orchestration.components import OrchestrationComponents
from .orchestration.contracts import HumanApprovalState, StepRunStatus
from .orchestration.pipeline import MasterPipelineOrchestrator, PipelineRequest
from .orchestration.pi_sandbox import PiSandboxConfig


def _parse_positive_int_env(var_name: str, default: int) -> int:
    raw = os.getenv(var_name)
    if raw is None or not raw.strip():
        return default

    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"Invalid {var_name}={raw!r}; expected an integer") from exc

    if value <= 0:
        raise RuntimeError(f"{var_name} must be > 0")

    return value


def _build_components() -> OrchestrationComponents:
    mode = os.getenv("FSI_AGENT_MODE", "mock").lower().strip()
    workspace_root = Path(os.getenv("PI_WORKSPACE_ROOT", "/tmp/finsmol-workspace"))

    pi_config = PiSandboxConfig(
        workspace_root=workspace_root,
        timeout_seconds=_parse_positive_int_env("FSI_PI_TIMEOUT_SECONDS", 180),
        deterministic_seed=_parse_positive_int_env("FSI_PI_DETERMINISTIC_SEED", 42),
    )

    default_backtest_mode = "mock" if mode == "mock" else "pi"
    backtest_mode = os.getenv("FSI_BACKTEST_MODE", default_backtest_mode).lower().strip()

    backtest_runner = None
    if backtest_mode == "mock":
        backtest_runner = MockBacktestRunner()
    elif backtest_mode != "pi":
        raise RuntimeError(
            f"Unsupported FSI_BACKTEST_MODE={backtest_mode!r}. Supported: 'mock', 'pi'."
        )

    if mode == "mock":
        return OrchestrationComponents(
            agent_client=MockManagedAgentClient(),
            pi_config=pi_config,
            backtest_runner=backtest_runner,
        )

    if mode == "managed":
        try:
            managed_client = NimManagedAgentClient.from_env()
        except NimConfigError as exc:
            raise RuntimeError(f"Invalid managed-agent configuration: {exc}") from exc

        return OrchestrationComponents(
            agent_client=managed_client,
            pi_config=pi_config,
            backtest_runner=backtest_runner,
        )

    raise RuntimeError(
        f"Unsupported FSI_AGENT_MODE={mode!r}. Supported modes: 'mock', 'managed'."
    )


app = FastAPI(title="FinSmolAgent API", version="0.1.0")

cors_origins = os.getenv("FSI_CORS_ALLOW_ORIGINS", "*")
allow_origins = [origin.strip() for origin in cors_origins.split(",") if origin.strip()] or ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

registry = RunRegistry()
event_broker = EventBroker()
components = _build_components()
orchestrator = MasterPipelineOrchestrator(components=components)


@app.on_event("shutdown")
async def _shutdown_components() -> None:
    maybe_close = getattr(components.agent_client, "aclose", None)
    if not callable(maybe_close):
        return

    close_result = maybe_close()
    if asyncio.iscoroutine(close_result):
        await close_result


async def _emit_status(run_id: str, event: dict[str, Any]) -> None:
    await event_broker.publish(run_id, event)

    if event.get("type") != "PIPELINE_STATUS":
        return

    data = event.get("data", {})
    status = StepRunStatus(data.get("status", StepRunStatus.RUNNING.value))
    current_step = data.get("current_step")

    approval_state = None
    blocked_at_step = None
    if status == StepRunStatus.BLOCKED_AWAITING_APPROVAL:
        approval_state = HumanApprovalState.PENDING
        blocked_at_step = current_step

    await registry.update_status(
        run_id,
        status=status,
        current_step=current_step,
        blocked_at_step=blocked_at_step,
        approval_state=approval_state,
    )


async def _execute_pipeline(
    run_id: str,
    request_payload: RunPipelineRequest,
    *,
    approval_override: bool,
) -> None:
    await registry.update_status(run_id, status=StepRunStatus.RUNNING)

    packet_id = request_payload.packet_id
    if request_payload.simulate_blocked_kyc and "EDD" not in packet_id.upper():
        packet_id = f"{packet_id}-EDD"

    pipeline_request = PipelineRequest(
        run_id=run_id,
        packet_id=packet_id,
        sector_or_theme=request_payload.sector_or_theme,
        angle=request_payload.angle,
        ticker=request_payload.ticker,
        earnings_period=request_payload.earnings_period,
        fund=request_payload.fund,
        as_of=request_payload.as_of,
    )

    def emit(event: dict[str, Any]) -> None:
        asyncio.create_task(_emit_status(run_id, event))

    try:
        result = await orchestrator.run(
            pipeline_request,
            emit_status=emit,
            approval_override=approval_override,
        )
        await registry.set_result(run_id, result)

        if result.get("approval_state") == HumanApprovalState.PENDING.value:
            await registry.update_status(
                run_id,
                status=StepRunStatus.BLOCKED_AWAITING_APPROVAL,
                current_step=result.get("blocked_at_step"),
                blocked_at_step=result.get("blocked_at_step"),
                approval_state=HumanApprovalState.PENDING,
            )
            await event_broker.publish(
                run_id,
                {
                    "type": "APPROVAL_REQUIRED",
                    "data": {
                        "run_id": run_id,
                        "stage": result.get("blocked_at_step", "HUMAN_REVIEW"),
                        "reason": "KYC disposition requires compliance sign-off",
                        "required_role": "COMPLIANCE_OFFICER",
                    },
                },
            )
            return

        await registry.update_status(
            run_id,
            status=StepRunStatus.SUCCESS,
            current_step="PERSIST_AND_COMPARE",
            blocked_at_step=None,
            approval_state=HumanApprovalState.APPROVED if approval_override else HumanApprovalState.NOT_REQUIRED,
        )

        await event_broker.publish(
            run_id,
            {
                "type": "EXECUTION_COMPLETE",
                "data": {
                    "run_id": run_id,
                    "metrics": result.get("backtest_metrics", {}),
                    "backtest_result_path": result.get("backtest_result_path"),
                },
            },
        )
    except Exception as exc:  # pragma: no cover - scaffold-level guardrail
        await registry.set_error(run_id, str(exc))
        await registry.update_status(run_id, status=StepRunStatus.FAILED)
        await event_broker.publish(
            run_id,
            {
                "type": "TERMINAL_TRACE",
                "data": {
                    "source": "SYSTEM",
                    "message": f"Pipeline failure: {exc}",
                },
            },
        )
    finally:
        await registry.clear_task(run_id)


async def _start_pipeline_task(
    run_id: str,
    payload: RunPipelineRequest,
    *,
    approval_override: bool,
) -> None:
    task = asyncio.create_task(
        _execute_pipeline(
            run_id,
            payload,
            approval_override=approval_override,
        )
    )
    await registry.attach_task(run_id, task)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": os.getenv("FSI_AGENT_MODE", "mock")}


@app.post("/api/run-pipeline", response_model=RunPipelineAcceptedResponse)
async def run_pipeline(payload: RunPipelineRequest) -> RunPipelineAcceptedResponse:
    run_id = payload.resolved_run_id()

    try:
        await registry.create_run(run_id, request_payload=payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    await _start_pipeline_task(run_id, payload, approval_override=False)

    return RunPipelineAcceptedResponse(
        run_id=run_id,
        status=StepRunStatus.RUNNING,
        approval_state=HumanApprovalState.NOT_REQUIRED,
    )


def _as_optional_string(value: Any) -> str | None:
    if not isinstance(value, str):
        return None

    normalized = value.strip()
    return normalized or None


@app.get("/api/runs", response_model=RunListResponse)
async def list_runs(limit: int = Query(default=25, ge=1, le=200)) -> RunListResponse:
    records = await registry.list_runs(limit=limit)

    runs = [
        RunSummaryResponse(
            run_id=record.run_id,
            status=record.status,
            approval_state=record.approval_state,
            current_step=record.current_step,
            created_at=record.created_at,
            started_at=record.started_at,
            finished_at=record.finished_at,
            packet_id=_as_optional_string(record.request_payload.get("packet_id")),
            ticker=_as_optional_string(record.request_payload.get("ticker")),
            fund=_as_optional_string(record.request_payload.get("fund")),
        )
        for record in records
    ]

    return RunListResponse(runs=runs)


@app.get("/api/runs/{run_id}", response_model=RunStatusResponse)
async def get_run_status(run_id: str) -> RunStatusResponse:
    record = await registry.get_run(run_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    return RunStatusResponse(
        run_id=record.run_id,
        status=record.status,
        approval_state=record.approval_state,
        current_step=record.current_step,
        blocked_at_step=record.blocked_at_step,
        created_at=record.created_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
        result=record.result,
        error=record.error,
        approvals=record.approvals,
    )


@app.get("/api/runs/{run_id}/events", response_model=RunEventsResponse)
async def get_run_events(run_id: str) -> RunEventsResponse:
    record = await registry.get_run(run_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    return RunEventsResponse(run_id=run_id, events=await event_broker.history(run_id))


@app.post("/api/runs/{run_id}/approve", response_model=ApprovalResponse)
async def approve_run(run_id: str, payload: ApprovalRequest) -> ApprovalResponse:
    record = await registry.get_run(run_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")

    if record.approval_state != HumanApprovalState.PENDING:
        raise HTTPException(
            status_code=409,
            detail=f"Run {run_id} is not awaiting approval (state={record.approval_state.value})",
        )

    approval_event = {
        "approver_id": payload.approver_id,
        "decision": payload.decision.value,
        "rationale": payload.rationale,
        "timestamp": datetime.utcnow().isoformat(),
    }
    await registry.add_approval(run_id, approval_event)

    await event_broker.publish(
        run_id,
        {
            "type": "APPROVAL_RESOLVED",
            "data": {
                "run_id": run_id,
                "decision": payload.decision.value,
                "approver_id": payload.approver_id,
            },
        },
    )

    if payload.decision == ApprovalDecision.REJECTED:
        await registry.update_status(
            run_id,
            status=StepRunStatus.FAILED,
            approval_state=HumanApprovalState.REJECTED,
        )
        return ApprovalResponse(
            run_id=run_id,
            decision=payload.decision,
            approval_state=HumanApprovalState.REJECTED,
        )

    await registry.update_status(
        run_id,
        status=StepRunStatus.RUNNING,
        blocked_at_step=None,
        approval_state=HumanApprovalState.APPROVED,
    )

    current_task = await registry.get_task(run_id)
    if current_task and not current_task.done():
        raise HTTPException(status_code=409, detail=f"Run {run_id} already has an active task")

    rerun_payload = RunPipelineRequest.model_validate(record.request_payload)
    await _start_pipeline_task(run_id, rerun_payload, approval_override=True)

    return ApprovalResponse(
        run_id=run_id,
        decision=payload.decision,
        approval_state=HumanApprovalState.APPROVED,
    )


@app.websocket("/ws/runs/{run_id}")
async def ws_run_stream(websocket: WebSocket, run_id: str) -> None:
    await websocket.accept()

    record = await registry.get_run(run_id)
    if record:
        await websocket.send_json(
            {
                "type": "RUN_SNAPSHOT",
                "data": {
                    "run_id": record.run_id,
                    "status": record.status.value,
                    "approval_state": record.approval_state.value,
                    "current_step": record.current_step,
                    "blocked_at_step": record.blocked_at_step,
                    "created_at": record.created_at.isoformat(),
                    "started_at": record.started_at.isoformat() if record.started_at else None,
                    "finished_at": record.finished_at.isoformat() if record.finished_at else None,
                    "result": record.result,
                    "error": record.error,
                },
            }
        )

    queue = await event_broker.subscribe(run_id)
    try:
        while True:
            event = await queue.get()
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        await event_broker.unsubscribe(run_id, queue)
