from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from .components import OrchestrationComponents
from .contracts import HumanApprovalState, PipelineStep, StepRunStatus


StatusEmitter = Callable[[dict[str, Any]], None]


@dataclass(slots=True)
class PipelineRequest:
    run_id: str
    packet_id: str
    sector_or_theme: str
    angle: str
    ticker: str
    earnings_period: str
    fund: str
    as_of: str


@dataclass(slots=True)
class MasterPipelineOrchestrator:
    components: OrchestrationComponents

    async def run(
        self,
        request: PipelineRequest,
        emit_status: StatusEmitter,
        *,
        approval_override: bool = False,
    ) -> dict[str, Any]:
        """Execute the full multi-agent pipeline with approval gates.

        This is scaffolding logic; wire in real persistence, approvals, and retries
        from your workflow engine.
        """

        started_at = datetime.utcnow().isoformat()
        completed_steps: list[str] = []

        def _emit(step: PipelineStep, status: StepRunStatus, description: str) -> None:
            emit_status(
                {
                    "type": "PIPELINE_STATUS",
                    "data": {
                        "run_id": request.run_id,
                        "current_step": step.value,
                        "status": status.value,
                        "description": description,
                        "completed_steps": completed_steps.copy(),
                    },
                }
            )

        # 1) KYC
        _emit(PipelineStep.DOCUMENT_PARSING, StepRunStatus.RUNNING, "Running KYC Screener")
        kyc = await self.components.run_kyc_screener(packet_id=request.packet_id, context_ref=request.run_id)
        completed_steps.append(PipelineStep.DOCUMENT_PARSING.value)

        # Human approval gate (explicit in architecture update)
        if (
            not approval_override
            and kyc.get("disposition") in {"request-docs", "escalate-EDD", "decline-recommend"}
        ):
            _emit(
                PipelineStep.HUMAN_REVIEW,
                StepRunStatus.BLOCKED_AWAITING_APPROVAL,
                "Waiting for compliance officer approval",
            )
            return {
                "run_id": request.run_id,
                "approval_state": HumanApprovalState.PENDING.value,
                "blocked_at_step": PipelineStep.HUMAN_REVIEW.value,
                "kyc": kyc,
            }

        # 2) Research
        _emit(PipelineStep.DATA_INGESTION, StepRunStatus.RUNNING, "Running market + earnings research")
        market = await self.components.run_market_researcher(
            sector_or_theme=request.sector_or_theme,
            angle=request.angle,
            context_ref=request.run_id,
        )
        earnings = await self.components.run_earnings_reviewer(
            ticker=request.ticker,
            period=request.earnings_period,
            context_ref=request.run_id,
        )
        completed_steps.append(PipelineStep.DATA_INGESTION.value)

        # 3) Model build
        _emit(PipelineStep.MODEL_BUILDING, StepRunStatus.RUNNING, "Running model builder")
        model = await self.components.run_model_builder(
            ticker=request.ticker,
            model_type="dcf",
            assumptions={"source": "research-stage"},
            context_ref=request.run_id,
        )
        completed_steps.append(PipelineStep.MODEL_BUILDING.value)

        # 4) Backtest
        _emit(PipelineStep.RUN_BACKTEST, StepRunStatus.RUNNING, "Running Pi backtest/optimization")
        backtest = await self.components.run_backtest_and_optimize(
            run_id=request.run_id,
            task_description=(
                f"Run portfolio optimization and backtest for {request.ticker} using latest model outputs"
            ),
        )
        completed_steps.append(PipelineStep.RUN_BACKTEST.value)

        backtest_payload: dict[str, Any] | None = None
        try:
            backtest_payload = json.loads(backtest.result_json_path.read_text(encoding="utf-8"))
        except Exception:
            backtest_payload = None

        # 5) Valuation / LP staging
        _emit(PipelineStep.PERSIST_AND_COMPARE, StepRunStatus.RUNNING, "Running valuation reviewer")
        valuation = await self.components.run_valuation_reviewer(
            fund=request.fund,
            as_of=request.as_of,
            context_ref=request.run_id,
        )
        completed_steps.append(PipelineStep.PERSIST_AND_COMPARE.value)

        _emit(PipelineStep.PERSIST_AND_COMPARE, StepRunStatus.SUCCESS, "Pipeline complete")

        return {
            "run_id": request.run_id,
            "started_at": started_at,
            "completed_steps": completed_steps,
            "kyc": kyc,
            "market": market,
            "earnings": earnings,
            "model": model,
            "backtest_result_path": str(backtest.result_json_path),
            "backtest_metrics": (backtest_payload or {}).get("metrics", {}),
            "backtest_payload": backtest_payload,
            "valuation": valuation,
        }
