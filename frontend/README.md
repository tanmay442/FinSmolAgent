# FinSmolAgent Frontend

Vite + React console for running and monitoring FinSmolAgent pipeline jobs.

## Features

- Start a pipeline run (`POST /api/run-pipeline`)
- Browse and open recent runs (`GET /api/runs`)
- Load an existing run by ID
- Live WebSocket stream (`/ws/runs/{run_id}`)
- Pipeline progression tracker by stage
- Approval actions for blocked KYC runs (`POST /api/runs/{run_id}/approve`)
- Metrics + backtest chart rendering from `backtest_payload.chart_series`

> The current backend runtime mode is `mock`, so sub-agent calls and backtest outputs are deterministic stubs.
> This validates orchestration, approval gates, and UI wiring only.

## Run locally

```bash
# terminal 1: backend
source .venv/bin/activate
export FSI_AGENT_MODE=mock
export PI_WORKSPACE_ROOT=/tmp/finsmol-workspace
uvicorn backend.app.main:app --reload

# terminal 2: frontend
cd frontend
npm install
npm run dev
```

The UI runs at `http://127.0.0.1:5173`.

## API target configuration

By default, the dev server proxies `/api` and `/ws` to `http://127.0.0.1:8000`.

If you want to call a remote backend directly, create `.env.local`:

```bash
VITE_API_BASE_URL=https://your-api-host
VITE_WS_BASE_URL=wss://your-api-host
```
