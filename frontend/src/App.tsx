import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  approveRun,
  getHealth,
  getRunEvents,
  getRuns,
  getRunStatus,
  getRunWsUrl,
  runPipeline,
  runtimeConfig,
} from "./api";
import type {
  ApprovalDecision,
  ChartSeriesPoint,
  HealthResponse,
  HumanApprovalState,
  RunEvent,
  RunPipelineRequest,
  RunStatusResponse,
  RunSummaryResponse,
  StepRunStatus,
} from "./types";

const STEP_RUN_STATUSES: StepRunStatus[] = [
  "PENDING",
  "RUNNING",
  "SUCCESS",
  "FAILED",
  "BLOCKED_AWAITING_APPROVAL",
];

const TERMINAL_STATUSES = new Set<StepRunStatus>(["SUCCESS", "FAILED"]);

const initialRequest: RunPipelineRequest = {
  packet_id: "PKT-2026-00318",
  sector_or_theme: "US data-center power",
  angle: "supply gap",
  ticker: "NVDA",
  earnings_period: "Q1-FY27",
  fund: "Growth-III",
  as_of: "2026-03-31",
  simulate_blocked_kyc: true,
};

const PIPELINE_STEPS = [
  "DOCUMENT_PARSING",
  "DATA_INGESTION",
  "MODEL_BUILDING",
  "RUN_BACKTEST",
  "PERSIST_AND_COMPARE",
  "HUMAN_REVIEW",
] as const;

const STEP_LABELS: Record<(typeof PIPELINE_STEPS)[number], string> = {
  DOCUMENT_PARSING: "Document parsing",
  DATA_INGESTION: "Data ingestion",
  MODEL_BUILDING: "Model building",
  RUN_BACKTEST: "Run backtest",
  PERSIST_AND_COMPARE: "Persist and compare",
  HUMAN_REVIEW: "Human review",
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isStepRunStatus(value: unknown): value is StepRunStatus {
  return typeof value === "string" && STEP_RUN_STATUSES.includes(value as StepRunStatus);
}

function statusTone(status: StepRunStatus | null | undefined): string {
  if (!status) {
    return "tone-muted";
  }

  if (status === "SUCCESS") {
    return "tone-success";
  }

  if (status === "FAILED") {
    return "tone-danger";
  }

  if (status === "BLOCKED_AWAITING_APPROVAL") {
    return "tone-warning";
  }

  return "tone-info";
}

function approvalTone(state: HumanApprovalState | null | undefined): string {
  if (!state) {
    return "tone-muted";
  }

  if (state === "APPROVED") {
    return "tone-success";
  }

  if (state === "REJECTED") {
    return "tone-danger";
  }

  if (state === "PENDING") {
    return "tone-warning";
  }

  return "tone-muted";
}

function metricLabel(key: string): string {
  return key
    .split("_")
    .map((part) => `${part.slice(0, 1).toUpperCase()}${part.slice(1)}`)
    .join(" ");
}

function metricValue(value: unknown): string {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "--";
  }

  if (Math.abs(value) >= 1) {
    return value.toFixed(2);
  }

  return value.toFixed(3);
}

function eventPreview(event: RunEvent): string {
  try {
    const raw = JSON.stringify(event.data);
    return raw.length > 160 ? `${raw.slice(0, 157)}...` : raw;
  } catch {
    return "[unserializable event payload]";
  }
}

function eventTimestamp(event: RunEvent): string | null {
  if (!isRecord(event.data)) {
    return null;
  }

  const timestamp = event.data.timestamp;
  return typeof timestamp === "string" ? timestamp : null;
}

function extractMetrics(status: RunStatusResponse | null): Array<[string, number]> {
  if (!status?.result || !isRecord(status.result)) {
    return [];
  }

  const metrics = status.result.backtest_metrics;
  if (!isRecord(metrics)) {
    return [];
  }

  return Object.entries(metrics).filter((entry): entry is [string, number] => typeof entry[1] === "number");
}

function extractChartSeries(status: RunStatusResponse | null): ChartSeriesPoint[] {
  if (!status?.result || !isRecord(status.result)) {
    return [];
  }

  const payload = status.result.backtest_payload;
  if (!isRecord(payload)) {
    return [];
  }

  const series = payload.chart_series;
  if (!Array.isArray(series)) {
    return [];
  }

  return series
    .filter((item): item is ChartSeriesPoint => {
      if (!isRecord(item)) {
        return false;
      }

      return (
        typeof item.date === "string" &&
        typeof item.strategy === "number" &&
        typeof item.benchmark === "number"
      );
    })
    .map((item) => ({
      date: item.date,
      strategy: item.strategy,
      benchmark: item.benchmark,
    }));
}

function parseRunEvent(value: unknown): RunEvent | null {
  if (!isRecord(value) || typeof value.type !== "string" || !isRecord(value.data)) {
    return null;
  }

  return {
    type: value.type,
    data: value.data,
  };
}

function extractCompletedSteps(events: RunEvent[]): Set<string> {
  for (let index = events.length - 1; index >= 0; index -= 1) {
    const event = events[index];
    if (event.type !== "PIPELINE_STATUS") {
      continue;
    }

    const completedSteps = event.data.completed_steps;
    if (!Array.isArray(completedSteps)) {
      continue;
    }

    return new Set(completedSteps.filter((entry): entry is string => typeof entry === "string"));
  }

  return new Set();
}

function stepClassName(
  step: (typeof PIPELINE_STEPS)[number],
  status: RunStatusResponse,
  completedSteps: Set<string>
): string {
  if (completedSteps.has(step)) {
    return "step-done";
  }

  if (status.status === "FAILED" && status.current_step === step) {
    return "step-failed";
  }

  if (status.status === "BLOCKED_AWAITING_APPROVAL" && status.current_step === step) {
    return "step-blocked";
  }

  if (status.current_step === step) {
    return "step-active";
  }

  if (step === "HUMAN_REVIEW" && status.approval_state !== "NOT_REQUIRED") {
    return status.approval_state === "PENDING" ? "step-blocked" : "step-done";
  }

  return "step-pending";
}

function runSummaryCaption(run: RunSummaryResponse): string {
  const parts = [run.packet_id, run.ticker, run.fund].filter((part): part is string => Boolean(part));
  return parts.length > 0 ? parts.join(" • ") : "No packet/ticker metadata";
}

type WsState = "idle" | "connecting" | "connected" | "disconnected" | "error";

export default function App() {
  const [request, setRequest] = useState<RunPipelineRequest>(initialRequest);
  const [lookupRunId, setLookupRunId] = useState("");
  const [runId, setRunId] = useState<string | null>(null);
  const [status, setStatus] = useState<RunStatusResponse | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [approverId, setApproverId] = useState("compliance.user1");
  const [approvalRationale, setApprovalRationale] = useState("EDD cleared");
  const [wsState, setWsState] = useState<WsState>("idle");
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [recentRunsLoading, setRecentRunsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [recentRuns, setRecentRuns] = useState<RunSummaryResponse[]>([]);

  const metrics = useMemo(() => extractMetrics(status), [status]);
  const chartSeries = useMemo(() => extractChartSeries(status), [status]);
  const newestEvents = useMemo(() => [...events].reverse(), [events]);
  const completedSteps = useMemo(() => extractCompletedSteps(events), [events]);

  const refreshHealth = useCallback(async () => {
    try {
      const nextHealth = await getHealth();
      setHealth(nextHealth);
    } catch {
      setHealth(null);
    }
  }, []);

  const refreshRunData = useCallback(async (targetRunId: string) => {
    setRefreshing(true);

    try {
      const [nextStatus, nextEvents] = await Promise.all([
        getRunStatus(targetRunId),
        getRunEvents(targetRunId),
      ]);

      setStatus(nextStatus);
      setEvents(nextEvents.events);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load run data");
    } finally {
      setRefreshing(false);
    }
  }, []);

  const refreshRunList = useCallback(async () => {
    setRecentRunsLoading(true);

    try {
      const nextRuns = await getRuns(30);
      setRecentRuns(nextRuns.runs);
    } catch {
      // Keep existing list on fetch errors.
    } finally {
      setRecentRunsLoading(false);
    }
  }, []);

  const openRun = useCallback(
    async (targetRunId: string) => {
      const normalizedRunId = targetRunId.trim();
      if (!normalizedRunId) {
        return;
      }

      setRunId(normalizedRunId);
      setLookupRunId(normalizedRunId);
      await refreshRunData(normalizedRunId);
    },
    [refreshRunData]
  );

  useEffect(() => {
    void refreshHealth();
    void refreshRunList();
  }, [refreshHealth, refreshRunList]);

  useEffect(() => {
    const interval = window.setInterval(() => {
      void refreshRunList();
    }, 5000);

    return () => {
      window.clearInterval(interval);
    };
  }, [refreshRunList]);

  useEffect(() => {
    if (!runId) {
      setWsState("idle");
      return;
    }

    setWsState("connecting");
    const socket = new WebSocket(getRunWsUrl(runId));

    socket.onopen = () => {
      setWsState("connected");
    };

    socket.onmessage = (message) => {
      let payload: unknown;
      try {
        payload = JSON.parse(String(message.data));
      } catch {
        return;
      }

      const parsedEvent = parseRunEvent(payload);
      if (!parsedEvent) {
        return;
      }

      setEvents((previous) => [...previous, parsedEvent].slice(-500));

      if (parsedEvent.type === "PIPELINE_STATUS") {
        const nextStatus = parsedEvent.data.status;
        const currentStep = parsedEvent.data.current_step;

        if (isStepRunStatus(nextStatus)) {
          setStatus((previous) => {
            if (!previous) {
              return previous;
            }

            return {
              ...previous,
              status: nextStatus,
              current_step: typeof currentStep === "string" ? currentStep : previous.current_step,
              approval_state:
                nextStatus === "BLOCKED_AWAITING_APPROVAL" ? "PENDING" : previous.approval_state,
            };
          });
        }

        return;
      }

      if (
        parsedEvent.type === "RUN_SNAPSHOT" ||
        parsedEvent.type === "APPROVAL_REQUIRED" ||
        parsedEvent.type === "APPROVAL_RESOLVED" ||
        parsedEvent.type === "EXECUTION_COMPLETE" ||
        parsedEvent.type === "TERMINAL_TRACE"
      ) {
        void refreshRunData(runId);
      }
    };

    socket.onerror = () => {
      setWsState("error");
    };

    socket.onclose = () => {
      setWsState((previous) => (previous === "error" ? previous : "disconnected"));
    };

    return () => {
      socket.close();
    };
  }, [runId, refreshRunData]);

  useEffect(() => {
    if (!runId) {
      return;
    }

    if (status && TERMINAL_STATUSES.has(status.status)) {
      return;
    }

    const interval = window.setInterval(() => {
      void refreshRunData(runId);
    }, 2500);

    return () => {
      window.clearInterval(interval);
    };
  }, [runId, status, refreshRunData]);

  async function handleRunSubmit(event: React.FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setError(null);
    setBusy(true);

    try {
      const payload: RunPipelineRequest = {
        ...request,
        run_id: request.run_id?.trim() || undefined,
      };

      const accepted = await runPipeline(payload);
      await openRun(accepted.run_id);
      await refreshRunList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start run");
    } finally {
      setBusy(false);
    }
  }

  async function handleLoadRun(): Promise<void> {
    const targetRunId = lookupRunId.trim();
    if (!targetRunId) {
      return;
    }

    await openRun(targetRunId);
  }

  async function handleApproval(decision: ApprovalDecision): Promise<void> {
    if (!runId) {
      return;
    }

    setError(null);
    setBusy(true);

    try {
      await approveRun(runId, {
        approver_id: approverId,
        decision,
        rationale: approvalRationale.trim() || undefined,
      });

      await refreshRunData(runId);
      await refreshRunList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit approval decision");
    } finally {
      setBusy(false);
    }
  }

  const approvalPending = status?.approval_state === "PENDING";
  const isMockMode = health?.mode === "mock";

  return (
    <div className="app-shell">
      <header className="page-header">
        <div>
          <h1>FinSmolAgent</h1>
          <p>Launch orchestrated runs, watch live execution, and resolve compliance approval gates.</p>
        </div>
        <div className="header-meta">
          <span className={`pill ${health?.status === "ok" ? "tone-success" : "tone-warning"}`}>
            API {health?.status ?? "offline"}
          </span>
          <span className={`pill ${isMockMode ? "tone-warning" : "tone-muted"}`}>
            Mode {health?.mode ?? "unknown"}
          </span>
          <span className="pill tone-muted">HTTP {runtimeConfig.apiBase}</span>
        </div>
      </header>

      {isMockMode ? (
        <div className="notice notice-warning">
          Mock mode is active — managed sub-agents are simulated. You are testing orchestration plumbing.
        </div>
      ) : null}

      {error ? <div className="notice notice-danger">{error}</div> : null}

      <main className="layout-grid">
        <section className="panel">
          <h2>Start pipeline run</h2>
          <form className="run-form" onSubmit={handleRunSubmit}>
            <label>
              Packet ID
              <input
                required
                value={request.packet_id}
                onChange={(event) => setRequest((prev) => ({ ...prev, packet_id: event.target.value }))}
              />
            </label>

            <label>
              Sector or theme
              <input
                required
                value={request.sector_or_theme}
                onChange={(event) =>
                  setRequest((prev) => ({ ...prev, sector_or_theme: event.target.value }))
                }
              />
            </label>

            <label>
              Research angle
              <input
                required
                value={request.angle}
                onChange={(event) => setRequest((prev) => ({ ...prev, angle: event.target.value }))}
              />
            </label>

            <div className="form-split">
              <label>
                Ticker
                <input
                  required
                  value={request.ticker}
                  onChange={(event) => setRequest((prev) => ({ ...prev, ticker: event.target.value }))}
                />
              </label>

              <label>
                Earnings period
                <input
                  required
                  value={request.earnings_period}
                  onChange={(event) =>
                    setRequest((prev) => ({ ...prev, earnings_period: event.target.value }))
                  }
                />
              </label>
            </div>

            <div className="form-split">
              <label>
                Fund
                <input
                  required
                  value={request.fund}
                  onChange={(event) => setRequest((prev) => ({ ...prev, fund: event.target.value }))}
                />
              </label>

              <label>
                As of
                <input
                  required
                  type="date"
                  value={request.as_of}
                  onChange={(event) => setRequest((prev) => ({ ...prev, as_of: event.target.value }))}
                />
              </label>
            </div>

            <label>
              Optional run ID
              <input
                placeholder="leave blank to auto-generate"
                value={request.run_id ?? ""}
                onChange={(event) => setRequest((prev) => ({ ...prev, run_id: event.target.value }))}
              />
            </label>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={Boolean(request.simulate_blocked_kyc)}
                onChange={(event) =>
                  setRequest((prev) => ({ ...prev, simulate_blocked_kyc: event.target.checked }))
                }
              />
              Simulate blocked KYC (forces approval gate)
            </label>

            <button className="button button-primary" type="submit" disabled={busy}>
              {busy ? "Starting run..." : "Start pipeline"}
            </button>
          </form>

          <div className="divider" />

          <h3>Load existing run</h3>
          <div className="inline-actions">
            <input
              placeholder="run_id"
              value={lookupRunId}
              onChange={(event) => setLookupRunId(event.target.value)}
            />
            <button
              className="button"
              type="button"
              onClick={() => {
                void handleLoadRun();
              }}
              disabled={!lookupRunId.trim() || refreshing}
            >
              {refreshing ? "Loading..." : "Load"}
            </button>
          </div>

          <div className="divider" />

          <div className="list-header">
            <h3>Recent runs</h3>
            <button
              className="button button-ghost"
              type="button"
              onClick={() => {
                void refreshRunList();
              }}
              disabled={recentRunsLoading}
            >
              {recentRunsLoading ? "Refreshing..." : "Refresh"}
            </button>
          </div>

          {recentRuns.length === 0 ? (
            <p className="muted">No runs yet. Start a pipeline run to populate this list.</p>
          ) : (
            <ul className="run-list">
              {recentRuns.map((run) => (
                <li key={run.run_id}>
                  <button
                    className={`run-list-item ${run.run_id === runId ? "run-list-item-active" : ""}`}
                    type="button"
                    onClick={() => {
                      void openRun(run.run_id);
                    }}
                  >
                    <span className={`pill ${statusTone(run.status)}`}>{run.status}</span>
                    <strong>{run.run_id}</strong>
                    <span>{runSummaryCaption(run)}</span>
                    <small>{new Date(run.created_at).toLocaleString()}</small>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel monitor-panel">
          <div className="monitor-header">
            <h2>Run monitor</h2>
            <div className="header-meta">
              <span className={`pill ${statusTone(status?.status)}`}>Status {status?.status ?? "--"}</span>
              <span className={`pill ${approvalTone(status?.approval_state)}`}>
                Approval {status?.approval_state ?? "--"}
              </span>
              <span className={`pill ${wsState === "connected" ? "tone-success" : "tone-muted"}`}>
                WS {wsState}
              </span>
            </div>
          </div>

          {!status ? (
            <div className="empty-state">
              <p>Start a run or load an existing run to see live execution state.</p>
            </div>
          ) : (
            <>
              <dl className="metadata-grid">
                <div>
                  <dt>Run ID</dt>
                  <dd>{status.run_id}</dd>
                </div>
                <div>
                  <dt>Current step</dt>
                  <dd>{status.current_step ?? "--"}</dd>
                </div>
                <div>
                  <dt>Blocked at</dt>
                  <dd>{status.blocked_at_step ?? "--"}</dd>
                </div>
                <div>
                  <dt>Created</dt>
                  <dd>{new Date(status.created_at).toLocaleString()}</dd>
                </div>
                <div>
                  <dt>Started</dt>
                  <dd>{status.started_at ? new Date(status.started_at).toLocaleString() : "--"}</dd>
                </div>
                <div>
                  <dt>Finished</dt>
                  <dd>{status.finished_at ? new Date(status.finished_at).toLocaleString() : "--"}</dd>
                </div>
              </dl>

              <section>
                <h3>Pipeline progression</h3>
                <ol className="step-list">
                  {PIPELINE_STEPS.map((step) => {
                    const stepClass = stepClassName(step, status, completedSteps);
                    return (
                      <li className={`step-item ${stepClass}`} key={step}>
                        <div>
                          <strong>{STEP_LABELS[step]}</strong>
                          <span>{step}</span>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              </section>

              {approvalPending ? (
                <section className="approval-panel">
                  <h3>Compliance approval required</h3>
                  <p>
                    The run is blocked at the human review gate. Submit a compliance decision to continue.
                  </p>

                  <div className="form-split">
                    <label>
                      Approver ID
                      <input
                        value={approverId}
                        onChange={(event) => setApproverId(event.target.value)}
                        placeholder="compliance.user1"
                      />
                    </label>
                    <label>
                      Rationale
                      <input
                        value={approvalRationale}
                        onChange={(event) => setApprovalRationale(event.target.value)}
                        placeholder="EDD cleared"
                      />
                    </label>
                  </div>

                  <div className="inline-actions">
                    <button
                      className="button button-primary"
                      type="button"
                      onClick={() => {
                        void handleApproval("APPROVED");
                      }}
                      disabled={busy || !approverId.trim()}
                    >
                      Approve and resume
                    </button>
                    <button
                      className="button button-danger"
                      type="button"
                      onClick={() => {
                        void handleApproval("REJECTED");
                      }}
                      disabled={busy || !approverId.trim()}
                    >
                      Reject run
                    </button>
                  </div>
                </section>
              ) : null}

              {status.error ? <div className="notice notice-danger">{status.error}</div> : null}

              {metrics.length > 0 ? (
                <section>
                  <h3>Backtest metrics</h3>
                  <div className="metric-grid">
                    {metrics.map(([key, value]) => (
                      <article className="metric-card" key={key}>
                        <span>{metricLabel(key)}</span>
                        <strong>{metricValue(value)}</strong>
                      </article>
                    ))}
                  </div>
                </section>
              ) : null}

              {chartSeries.length > 0 ? (
                <section>
                  <h3>Backtest curve</h3>
                  <div className="chart-wrap">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={chartSeries} margin={{ top: 16, right: 20, left: 8, bottom: 8 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#27272a" />
                        <XAxis dataKey="date" tickLine={false} axisLine={false} tick={{ fill: "#9ca3af" }} />
                        <YAxis tickLine={false} axisLine={false} width={64} tick={{ fill: "#9ca3af" }} />
                        <Tooltip
                          contentStyle={{ background: "#1a1a1a", border: "1px solid #27272a", borderRadius: 8 }}
                          itemStyle={{ color: "#e5e5e5" }}
                        />
                        <Legend />
                        <Line
                          type="monotone"
                          dataKey="strategy"
                          stroke="#f59e0b"
                          strokeWidth={2}
                          dot={false}
                        />
                        <Line
                          type="monotone"
                          dataKey="benchmark"
                          stroke="#9ca3af"
                          strokeWidth={2}
                          dot={false}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </section>
              ) : null}

              <section>
                <h3>Approvals</h3>
                {status.approvals.length === 0 ? (
                  <p className="muted">No approval events recorded.</p>
                ) : (
                  <ul className="event-list">
                    {status.approvals.map((approval, index) => (
                      <li key={`${index}-${String(approval.timestamp ?? "no-ts")}`}>
                        <strong>{String(approval.decision ?? "UNKNOWN")}</strong>
                        <span>{String(approval.approver_id ?? "unknown")}</span>
                        <code>{String(approval.rationale ?? "")}</code>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section>
                <h3>Event stream ({events.length})</h3>
                {events.length === 0 ? (
                  <p className="muted">No events yet.</p>
                ) : (
                  <ul className="event-list event-list-large">
                    {newestEvents.map((event, index) => (
                      <li key={`${event.type}-${events.length - index}`}>
                        <strong>{event.type}</strong>
                        <span>{eventTimestamp(event) ?? ""}</span>
                        <code>{eventPreview(event)}</code>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          )}
        </section>
      </main>
    </div>
  );
}
