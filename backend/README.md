# FinSmolAgent Backend Scaffolding

This folder contains the extracted component pack and orchestration scaffolding.

## Structure

- `prompts/` — extracted system prompts + skills for target components
- `agent_manifests/` — extracted managed-agent cookbook manifests and subagents
- `schemas/v1/` — versioned JSON schema contracts for subagent outputs
- `app/orchestration/` — modular callable functions and pipeline scaffold
- `app/storage/` — persistence DDL and provenance repository scaffold
- `app/api/` + `app/main.py` — FastAPI endpoints + WebSocket stream
- `migrations/` — SQL migrations
- `scripts/apply_migrations.py` — migration runner

## Setup

```bash
# run from repository root
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt
```

## Run API

Two runtime modes are available:

### 1) Mock mode (local deterministic stubs)

```bash
export FSI_AGENT_MODE=mock
export FSI_BACKTEST_MODE=mock
export PI_WORKSPACE_ROOT=/tmp/finsmol-workspace
# optional, comma-separated origin allowlist for browser clients
export FSI_CORS_ALLOW_ORIGINS=http://127.0.0.1:5173,http://localhost:5173

# if your cwd is repository root:
uvicorn backend.app.main:app --reload

# if your cwd is backend/:
uvicorn app.main:app --reload
```

### 2) Managed mode (live NVIDIA NIM chat completions)

```bash
export FSI_AGENT_MODE=managed
# optional: keep backtest stubbed while validating managed-agent wiring
# export FSI_BACKTEST_MODE=mock
# default in managed mode is PI backtests:
export FSI_BACKTEST_MODE=pi

# NVIDIA NIM API credentials
# (either NIM_API_KEY or NVIDIA_API_KEY is accepted)
export NIM_API_KEY=nvapi-...
# Optional: override base URL (default: https://integrate.api.nvidia.com)
# export NIM_BASE_URL=https://integrate.api.nvidia.com
# Optional: override the chat-completions model (default: meta/llama-3.1-8b-instruct)
# export NIM_MODEL=meta/llama-3.1-8b-instruct
# Optional: chat completions path (default: /v1/chat/completions)
# export NIM_CHAT_COMPLETIONS_PATH=/v1/chat/completions
# Optional: per-call knobs
# export NIM_MAX_TOKENS=1024
# export NIM_TEMPERATURE=0.2
# export NIM_TIMEOUT_SECONDS=120

# Optional Pi runtime knobs
# export FSI_PI_TIMEOUT_SECONDS=180
# export FSI_PI_DETERMINISTIC_SEED=42

uvicorn backend.app.main:app --reload
```

## Verifying orchestration calls

In `mock` mode, backend logs print each simulated sub-agent invocation:

- `MOCK_AGENT_CALL agent=kyc-screener ...`
- `MOCK_AGENT_CALL agent=market-researcher ...`
- `MOCK_AGENT_CALL agent=earnings-reviewer ...`
- `MOCK_AGENT_CALL agent=model-builder ...`
- `MOCK_BACKTEST_CALL run_id=...`
- `MOCK_AGENT_CALL agent=valuation-reviewer ...`

In `managed` (NIM) mode, backend logs print live call traces:

- `NIM_AGENT_CALL agent=... endpoint=... model=...`
- `NIM_AGENT_CALL_OK agent=... endpoint=... output_keys=[...]`

Each agent has a built-in system prompt (`app/api/nim.py:_AGENT_SYSTEM_PROMPTS`) that instructs the
model to return a structured JSON object. The client parses the response and forwards the JSON
output to the orchestrator.

## Frontend console

A Vite + React monitoring UI is scaffolded in `frontend/`.

```bash
cd frontend
npm install
npm run dev
```

By default, the Vite dev server proxies `/api` and `/ws` to `http://127.0.0.1:8000`.

## Apply DB migrations

```bash
export DATABASE_URL=postgresql://user:pass@host:5432/dbname
python backend/scripts/apply_migrations.py
```

## Core callable modules

- `app/orchestration/components.py`
  - `run_kyc_screener(...)`
  - `run_market_researcher(...)`
  - `run_earnings_reviewer(...)`
  - `run_model_builder(...)`
  - `run_backtest_and_optimize(...)`
  - `run_valuation_reviewer(...)`
- `app/orchestration/pipeline.py`
  - `MasterPipelineOrchestrator.run(...)`

## HTTP / WebSocket surface

- `POST /api/run-pipeline` — start orchestration run
- `GET /api/runs` — list recent runs
- `GET /api/runs/{run_id}` — run status snapshot
- `GET /api/runs/{run_id}/events` — event history
- `POST /api/runs/{run_id}/approve` — resolve approval gate
- `GET /api/health` — liveness
- `WS /ws/runs/{run_id}` — live event stream

## Security guardrails included

- Handoff allowlist + payload schema validation (`handoff.py`)
- Pi sandbox runner with workspace jail, timeout, deterministic seed (`pi_sandbox.py`)
- Explicit human approval state handling in pipeline scaffold
- Provenance persistence hooks for every downstream metric
