from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from ..orchestration.contracts import HumanApprovalState, StepRunStatus


_UNSET = object()


class RunRecord(BaseModel):
    run_id: str
    status: StepRunStatus = StepRunStatus.PENDING
    approval_state: HumanApprovalState = HumanApprovalState.NOT_REQUIRED
    current_step: str | None = None
    blocked_at_step: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    request_payload: dict[str, Any]
    result: dict[str, Any] | None = None
    error: str | None = None
    approvals: list[dict[str, Any]] = Field(default_factory=list)


class RunRegistry:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._runs: dict[str, RunRecord] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    async def create_run(self, run_id: str, request_payload: dict[str, Any]) -> RunRecord:
        async with self._lock:
            if run_id in self._runs:
                raise ValueError(f"Run {run_id} already exists")
            record = RunRecord(run_id=run_id, request_payload=request_payload)
            self._runs[run_id] = record
            return record.model_copy(deep=True)

    async def get_run(self, run_id: str) -> RunRecord | None:
        async with self._lock:
            record = self._runs.get(run_id)
            return record.model_copy(deep=True) if record else None

    async def list_runs(self, *, limit: int = 25) -> list[RunRecord]:
        async with self._lock:
            records = sorted(self._runs.values(), key=lambda record: record.created_at, reverse=True)
            return [record.model_copy(deep=True) for record in records[:limit]]

    async def update_status(
        self,
        run_id: str,
        *,
        status: StepRunStatus,
        current_step: str | None | object = _UNSET,
        blocked_at_step: str | None | object = _UNSET,
        approval_state: HumanApprovalState | None = None,
    ) -> None:
        async with self._lock:
            record = self._runs[run_id]
            record.status = status
            if current_step is not _UNSET:
                record.current_step = current_step if isinstance(current_step, str) else None
            if blocked_at_step is not _UNSET:
                record.blocked_at_step = blocked_at_step if isinstance(blocked_at_step, str) else None
            if approval_state is not None:
                record.approval_state = approval_state
            if status == StepRunStatus.RUNNING and record.started_at is None:
                record.started_at = datetime.utcnow()
            if status in {StepRunStatus.SUCCESS, StepRunStatus.FAILED}:
                record.finished_at = datetime.utcnow()

    async def set_result(self, run_id: str, result: dict[str, Any]) -> None:
        async with self._lock:
            self._runs[run_id].result = result

    async def set_error(self, run_id: str, error: str) -> None:
        async with self._lock:
            self._runs[run_id].error = error

    async def add_approval(self, run_id: str, approval_event: dict[str, Any]) -> None:
        async with self._lock:
            self._runs[run_id].approvals.append(approval_event)

    async def attach_task(self, run_id: str, task: asyncio.Task[None]) -> None:
        async with self._lock:
            self._tasks[run_id] = task

    async def get_task(self, run_id: str) -> asyncio.Task[None] | None:
        async with self._lock:
            return self._tasks.get(run_id)

    async def clear_task(self, run_id: str) -> None:
        async with self._lock:
            self._tasks.pop(run_id, None)


class EventBroker:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._subs: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}

    async def publish(self, run_id: str, event: dict[str, Any]) -> None:
        async with self._lock:
            self._events.setdefault(run_id, []).append(event)
            for q in self._subs.get(run_id, set()):
                try:
                    q.put_nowait(event)
                except asyncio.QueueFull:
                    # Drop oldest by consuming one, then retry.
                    try:
                        _ = q.get_nowait()
                        q.put_nowait(event)
                    except Exception:
                        pass

    async def history(self, run_id: str) -> list[dict[str, Any]]:
        async with self._lock:
            return list(self._events.get(run_id, []))

    async def subscribe(self, run_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
        async with self._lock:
            self._subs.setdefault(run_id, set()).add(q)
        return q

    async def unsubscribe(self, run_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        async with self._lock:
            if run_id in self._subs:
                self._subs[run_id].discard(queue)
                if not self._subs[run_id]:
                    self._subs.pop(run_id, None)
