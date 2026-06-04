from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from ..orchestration.contracts import HumanApprovalState, StepRunStatus


class RunPipelineRequest(BaseModel):
    packet_id: str = Field(..., min_length=1, max_length=64)
    sector_or_theme: str = Field(..., min_length=1, max_length=200)
    angle: str = Field(..., min_length=1, max_length=200)
    ticker: str = Field(..., min_length=1, max_length=12)
    earnings_period: str = Field(..., min_length=1, max_length=32)
    fund: str = Field(..., min_length=1, max_length=64)
    as_of: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    run_id: str | None = Field(default=None, max_length=128)
    simulate_blocked_kyc: bool = False

    def resolved_run_id(self) -> str:
        return self.run_id or str(uuid4())


class RunPipelineAcceptedResponse(BaseModel):
    run_id: str
    status: StepRunStatus
    approval_state: HumanApprovalState


class ApprovalDecision(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ApprovalRequest(BaseModel):
    approver_id: str = Field(..., min_length=1, max_length=128)
    decision: ApprovalDecision
    rationale: str | None = Field(default=None, max_length=4000)


class ApprovalResponse(BaseModel):
    run_id: str
    decision: ApprovalDecision
    approval_state: HumanApprovalState


class RunStatusResponse(BaseModel):
    run_id: str
    status: StepRunStatus
    approval_state: HumanApprovalState
    current_step: str | None
    blocked_at_step: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    result: dict[str, Any] | None
    error: str | None
    approvals: list[dict[str, Any]] = Field(default_factory=list)


class RunSummaryResponse(BaseModel):
    run_id: str
    status: StepRunStatus
    approval_state: HumanApprovalState
    current_step: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    packet_id: str | None = None
    ticker: str | None = None
    fund: str | None = None


class RunListResponse(BaseModel):
    runs: list[RunSummaryResponse] = Field(default_factory=list)


class RunEventsResponse(BaseModel):
    run_id: str
    events: list[dict[str, Any]]
