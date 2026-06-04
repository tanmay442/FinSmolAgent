export type StepRunStatus =
  | "PENDING"
  | "RUNNING"
  | "SUCCESS"
  | "FAILED"
  | "BLOCKED_AWAITING_APPROVAL";

export type HumanApprovalState = "NOT_REQUIRED" | "PENDING" | "APPROVED" | "REJECTED";

export interface RunPipelineRequest {
  packet_id: string;
  sector_or_theme: string;
  angle: string;
  ticker: string;
  earnings_period: string;
  fund: string;
  as_of: string;
  run_id?: string;
  simulate_blocked_kyc?: boolean;
}

export interface RunPipelineAcceptedResponse {
  run_id: string;
  status: StepRunStatus;
  approval_state: HumanApprovalState;
}

export type ApprovalDecision = "APPROVED" | "REJECTED";

export interface ApprovalRequest {
  approver_id: string;
  decision: ApprovalDecision;
  rationale?: string;
}

export interface ApprovalResponse {
  run_id: string;
  decision: ApprovalDecision;
  approval_state: HumanApprovalState;
}

export interface RunStatusResponse {
  run_id: string;
  status: StepRunStatus;
  approval_state: HumanApprovalState;
  current_step: string | null;
  blocked_at_step: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  result: Record<string, unknown> | null;
  error: string | null;
  approvals: Array<Record<string, unknown>>;
}

export interface RunSummaryResponse {
  run_id: string;
  status: StepRunStatus;
  approval_state: HumanApprovalState;
  current_step: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  packet_id: string | null;
  ticker: string | null;
  fund: string | null;
}

export interface RunListResponse {
  runs: RunSummaryResponse[];
}

export interface RunEventsResponse {
  run_id: string;
  events: RunEvent[];
}

export interface RunEvent {
  type: string;
  data: Record<string, unknown>;
}

export interface HealthResponse {
  status: string;
  mode: string;
}

export interface ChartSeriesPoint {
  date: string;
  strategy: number;
  benchmark: number;
}
