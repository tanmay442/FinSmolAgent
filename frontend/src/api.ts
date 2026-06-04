import type {
  ApprovalRequest,
  ApprovalResponse,
  HealthResponse,
  RunEventsResponse,
  RunListResponse,
  RunPipelineAcceptedResponse,
  RunPipelineRequest,
  RunStatusResponse,
} from "./types";

const rawApiBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ?? "";
const rawWsBase = (import.meta.env.VITE_WS_BASE_URL as string | undefined)?.trim() ?? "";

function trimTrailingSlash(value: string): string {
  return value.endsWith("/") ? value.slice(0, -1) : value;
}

const API_BASE = trimTrailingSlash(rawApiBase);
const WS_BASE = trimTrailingSlash(rawWsBase);

function buildUrl(path: string): string {
  if (!path.startsWith("/")) {
    throw new Error(`Expected absolute API path, got: ${path}`);
  }

  return API_BASE ? `${API_BASE}${path}` : path;
}

function parseErrorMessage(payload: unknown, fallback: string): string {
  if (typeof payload === "string" && payload.trim()) {
    return payload;
  }

  if (payload && typeof payload === "object") {
    const maybeDetail = (payload as Record<string, unknown>).detail;
    if (typeof maybeDetail === "string" && maybeDetail.trim()) {
      return maybeDetail;
    }
  }

  return fallback;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(buildUrl(path), {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  const text = await response.text();
  let payload: unknown = null;

  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }

  if (!response.ok) {
    throw new Error(parseErrorMessage(payload, `Request failed (${response.status})`));
  }

  return payload as T;
}

export async function getHealth(): Promise<HealthResponse> {
  return await requestJson<HealthResponse>("/api/health", { method: "GET" });
}

export async function runPipeline(payload: RunPipelineRequest): Promise<RunPipelineAcceptedResponse> {
  return await requestJson<RunPipelineAcceptedResponse>("/api/run-pipeline", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getRuns(limit = 25): Promise<RunListResponse> {
  const normalized = Math.max(1, Math.min(200, Math.floor(limit)));
  return await requestJson<RunListResponse>(`/api/runs?limit=${normalized}`, {
    method: "GET",
  });
}

export async function getRunStatus(runId: string): Promise<RunStatusResponse> {
  return await requestJson<RunStatusResponse>(`/api/runs/${encodeURIComponent(runId)}`, {
    method: "GET",
  });
}

export async function getRunEvents(runId: string): Promise<RunEventsResponse> {
  return await requestJson<RunEventsResponse>(`/api/runs/${encodeURIComponent(runId)}/events`, {
    method: "GET",
  });
}

export async function approveRun(runId: string, payload: ApprovalRequest): Promise<ApprovalResponse> {
  return await requestJson<ApprovalResponse>(`/api/runs/${encodeURIComponent(runId)}/approve`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getRunWsUrl(runId: string): string {
  const path = `/ws/runs/${encodeURIComponent(runId)}`;

  if (WS_BASE) {
    return `${WS_BASE}${path}`;
  }

  if (API_BASE && API_BASE.startsWith("http")) {
    const url = new URL(API_BASE);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    url.pathname = path;
    url.search = "";
    return url.toString();
  }

  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${path}`;
}

export const runtimeConfig = {
  apiBase: API_BASE || "(vite proxy)",
  wsBase: WS_BASE || "(derived)",
};
