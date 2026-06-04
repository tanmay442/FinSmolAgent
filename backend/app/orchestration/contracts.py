from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class PipelineStep(str, Enum):
    USER_INPUT = "USER_INPUT"
    DOCUMENT_PARSING = "DOCUMENT_PARSING"
    DATA_INGESTION = "DATA_INGESTION"
    FEATURE_ENGINEERING = "FEATURE_ENGINEERING"
    PI_CODE_GENERATION = "PI_CODE_GENERATION"
    RUN_BACKTEST = "RUN_BACKTEST"
    MODEL_BUILDING = "MODEL_BUILDING"
    PERSIST_AND_COMPARE = "PERSIST_AND_COMPARE"
    HUMAN_REVIEW = "HUMAN_REVIEW"


class StepRunStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    BLOCKED_AWAITING_APPROVAL = "BLOCKED_AWAITING_APPROVAL"


class HumanApprovalState(str, Enum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class SourceReference(BaseModel):
    source_system: str = Field(..., description="e.g., FactSet, SEC, KYC packet")
    source_document: str = Field(..., description="Document or endpoint identifier")
    source_location: str = Field(..., description="Page/cell/line locator")
    retrieved_at: datetime
    confidence: float = Field(ge=0, le=1)


class ProvenanceRecord(BaseModel):
    run_id: str
    pipeline_step: PipelineStep
    metric_key: str
    metric_value: float | str | bool
    unit: str | None = None
    source: SourceReference


class HandoffPayload(BaseModel):
    event: str = Field(..., max_length=2000)
    context_ref: str | None = Field(default=None, max_length=256)


class HandoffRequest(BaseModel):
    type: Literal["handoff_request"]
    target_agent: str
    payload: HandoffPayload


class PipelineStatusEvent(BaseModel):
    type: Literal["PIPELINE_STATUS"] = "PIPELINE_STATUS"
    data: dict[str, Any]


class TerminalTraceEvent(BaseModel):
    type: Literal["TERMINAL_TRACE"] = "TERMINAL_TRACE"
    data: dict[str, Any]


class ExecutionCompleteEvent(BaseModel):
    type: Literal["EXECUTION_COMPLETE"] = "EXECUTION_COMPLETE"
    data: dict[str, Any]
