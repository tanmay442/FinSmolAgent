#!/usr/bin/env bash
# dev.sh
# Interactive dev launcher for FinSmolAgent.
#
# - Loads .env from the repo root (if present).
# - Prompts the user to choose mock vs managed (NVIDIA NIM) mode.
# - In managed mode, prompts for NIM_API_KEY if it is not already set
#   (and offers to save it to .env for next time).
# - Starts the FastAPI backend and the Vite dev server together.
# - Tails both logs to the terminal.
# - On Ctrl+C, cleanly tears down both processes.
#
# Usage:
#   ./scripts/dev.sh
#   ./scripts/dev.sh --no-prompt   # auto-pick defaults (mock)

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

LOG_DIR="${REPO_ROOT}/logs"
mkdir -p "${LOG_DIR}"
BACKEND_LOG="${LOG_DIR}/backend.log"
FRONTEND_LOG="${LOG_DIR}/frontend.log"
: > "${BACKEND_LOG}"
: > "${FRONTEND_LOG}"

# --- helpers ----------------------------------------------------------------

info() { printf '\033[1;36m[dev]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[dev]\033[0m %s\n' "$*"; }
err()  { printf '\033[1;31m[dev]\033[0m %s\n' "$*" >&2; }
ok()   { printf '\033[1;32m[dev]\033[0m %s\n' "$*"; }

BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  info "Shutting down..."
  if [[ -n "${BACKEND_PID}" ]] && kill -0 "${BACKEND_PID}" 2>/dev/null; then
    kill "${BACKEND_PID}" 2>/dev/null || true
  fi
  if [[ -n "${FRONTEND_PID}" ]] && kill -0 "${FRONTEND_PID}" 2>/dev/null; then
    kill "${FRONTEND_PID}" 2>/dev/null || true
  fi
  # Reap any stragglers (uvicorn reloader spawns child processes).
  pkill -P "${BACKEND_PID}" 2>/dev/null || true
  pkill -P "${FRONTEND_PID}" 2>/dev/null || true
  sleep 0.4
  if [[ -n "${BACKEND_PID}" ]] && kill -0 "${BACKEND_PID}" 2>/dev/null; then
    kill -9 "${BACKEND_PID}" 2>/dev/null || true
  fi
  if [[ -n "${FRONTEND_PID}" ]] && kill -0 "${FRONTEND_PID}" 2>/dev/null; then
    kill -9 "${FRONTEND_PID}" 2>/dev/null || true
  fi
  ok "Stopped."
}
trap cleanup EXIT INT TERM

prompt_choice() {
  local prompt="$1"; shift
  local default="$1"; shift
  local options=("$@")
  local answer
  while true; do
    read -r -p "$(printf '\033[1;36m[dev]\033[0m %s [%s] ' "${prompt}" "${default}")" answer || answer=""
    answer="${answer:-${default}}"
    for opt in "${options[@]}"; do
      if [[ "${answer}" == "${opt}" ]]; then
        printf '%s' "${answer}"
        return 0
      fi
    done
    warn "Please choose one of: ${options[*]}" >&2
  done
}

prompt_secret() {
  local prompt="$1"
  local value=""
  while [[ -z "${value}" ]]; do
    read -r -s -p "$(printf '\033[1;36m[dev]\033[0m %s: ' "${prompt}")" value
    # Print the trailing newline to the terminal only, so it doesn't get
    # captured by a caller using `$(prompt_secret ...)`.
    printf '\n' >&2
    if [[ -z "${value}" ]]; then
      warn "Value cannot be empty." >&2
    fi
  done
  printf '%s' "${value}"
}

prompt_yes_no() {
  local prompt="$1"
  local default="$2"
  local suffix="[y/N]"
  [[ "${default}" == "y" ]] && suffix="[Y/n]"
  local answer
  read -r -p "$(printf '\033[1;36m[dev]\033[0m %s %s ' "${prompt}" "${suffix}")" answer || answer=""
  answer="${answer:-${default}}"
  case "${answer,,}" in
    y|yes) return 0 ;;
    *)     return 1 ;;
  esac
}

append_env() {
  local key="$1" value="$2"
  local env_file="${REPO_ROOT}/.env"
  # Escape any double quotes in the value.
  local escaped="${value//\"/\\\"}"
  if [[ -f "${env_file}" ]] && grep -qE "^${key}=" "${env_file}"; then
    # Update existing key in place.
    sed -i.bak -E "s|^${key}=.*$|${key}=\"${escaped}\"|" "${env_file}" && rm -f "${env_file}.bak"
  else
    printf '%s="%s"\n' "${key}" "${escaped}" >> "${env_file}"
  fi
}

# --- preflight --------------------------------------------------------------

# Load .env (if present) into the current shell.
# shellcheck disable=SC1091
source "${REPO_ROOT}/scripts/load_env.sh"

if [[ ! -d "${REPO_ROOT}/backend/.venv" ]]; then
  err "Backend virtualenv missing: ${REPO_ROOT}/backend/.venv"
  err "Create it with: python3 -m venv backend/.venv && source backend/.venv/bin/activate && pip install -r backend/requirements.txt"
  exit 1
fi

if [[ ! -d "${REPO_ROOT}/frontend/node_modules" ]]; then
  warn "frontend/node_modules missing - running npm install..."
  (cd "${REPO_ROOT}/frontend" && npm install)
fi

NO_PROMPT=0
for arg in "$@"; do
  case "${arg}" in
    --no-prompt|-y) NO_PROMPT=1 ;;
    -h|--help)
      cat <<EOF
Usage: ./scripts/dev.sh [--no-prompt]

  --no-prompt   Skip the mode/API key prompts (uses existing env / defaults)
  -h, --help    Show this help

The launcher:
  1. Sources .env (if present) from the repo root.
  2. Asks for the agent mode (mock / managed) and NIM_API_KEY if needed.
  3. Starts the FastAPI backend on :8000 and the Vite dev server on :5173.
  4. Tails both logs. Ctrl+C stops both.
EOF
      exit 0
      ;;
    *) err "Unknown flag: ${arg}"; exit 2 ;;
  esac
done

# --- prompt for mode / api key ---------------------------------------------

CURRENT_MODE="${FSI_AGENT_MODE:-mock}"
CURRENT_KEY="${NIM_API_KEY:-${NVIDIA_API_KEY:-}}"
CHOSEN_MODE="${CURRENT_MODE}"

if [[ "${NO_PROMPT}" -eq 0 ]]; then
  echo
  info "FinSmolAgent dev launcher"
  echo
  echo "  Current .env / shell config:"
  echo "    FSI_AGENT_MODE   = ${CURRENT_MODE}"
  if [[ -n "${CURRENT_KEY}" ]]; then
    echo "    NIM_API_KEY      = (set, ${#CURRENT_KEY} chars)"
  else
    echo "    NIM_API_KEY      = (not set)"
  fi
  echo
  echo "  Choose agent runtime mode:"
  echo "    [1] mock    - deterministic local stubs, no external calls"
  echo "    [2] managed - live NVIDIA NIM chat completions (requires API key)"
  echo
  CHOSEN_MODE="$(prompt_choice 'Mode' '1' '1' '2')"
  case "${CHOSEN_MODE}" in
    1) CHOSEN_MODE="mock" ;;
    2) CHOSEN_MODE="managed" ;;
  esac
fi

# Force-update the runtime env we'll actually launch with.
export FSI_AGENT_MODE="${CHOSEN_MODE}"

# In managed mode, ensure NIM_API_KEY is set; prompt if not.
if [[ "${CHOSEN_MODE}" == "managed" ]]; then
  if [[ -z "${NIM_API_KEY:-}" && -z "${NVIDIA_API_KEY:-}" ]]; then
    echo
    warn "Managed mode selected but NIM_API_KEY is not set."
    info "Get a key at https://build.nvidia.com/ (free tier available)."
    echo
    NIM_API_KEY="$(prompt_secret 'Enter NIM_API_KEY')"
    export NIM_API_KEY
    if [[ "${NO_PROMPT}" -eq 0 ]] && prompt_yes_no 'Save to .env for next time?' y; then
      append_env "NIM_API_KEY" "${NIM_API_KEY}"
      ok "Saved to .env"
    fi
  else
    # Normalize to NIM_API_KEY.
    if [[ -n "${NVIDIA_API_KEY:-}" && -z "${NIM_API_KEY:-}" ]]; then
      export NIM_API_KEY="${NVIDIA_API_KEY}"
    fi
    ok "Using existing NIM_API_KEY (${#NIM_API_KEY} chars)"
  fi
fi

# In mock mode, also force a deterministic backtest stub.
if [[ "${CHOSEN_MODE}" == "mock" ]]; then
  export FSI_BACKTEST_MODE="${FSI_BACKTEST_MODE:-mock}"
fi
export PI_WORKSPACE_ROOT="${PI_WORKSPACE_ROOT:-/tmp/finsmol-workspace}"
export FSI_CORS_ALLOW_ORIGINS="${FSI_CORS_ALLOW_ORIGINS:-http://127.0.0.1:5173,http://localhost:5173}"

mkdir -p "${PI_WORKSPACE_ROOT}"

# --- start backend ----------------------------------------------------------

info "Starting backend in ${FSI_AGENT_MODE} mode..."
( cd "${REPO_ROOT}" && exec backend/.venv/bin/uvicorn backend.app.main:app \
    --host 127.0.0.1 --port 8000 ) >>"${BACKEND_LOG}" 2>&1 &
BACKEND_PID=$!

# Wait for backend health to come up (max ~10s).
for i in $(seq 1 20); do
  if curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:8000/api/health" 2>/dev/null | grep -q '200'; then
    ok "Backend healthy: http://127.0.0.1:8000"
    break
  fi
  if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
    err "Backend process died. Tail of ${BACKEND_LOG}:"
    tail -n 40 "${BACKEND_LOG}" || true
    exit 1
  fi
  sleep 0.5
done

if ! curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:8000/api/health" | grep -q '200'; then
  err "Backend did not become healthy within 10s."
  err "Tail of ${BACKEND_LOG}:"
  tail -n 40 "${BACKEND_LOG}" || true
  exit 1
fi

# --- start frontend ---------------------------------------------------------

info "Starting Vite dev server..."
( cd "${REPO_ROOT}/frontend" && exec npm run dev -- --host 127.0.0.1 --port 5173 --strictPort ) \
  >>"${FRONTEND_LOG}" 2>&1 &
FRONTEND_PID=$!

# Wait for Vite to come up.
for i in $(seq 1 30); do
  if curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:5173/" 2>/dev/null | grep -qE '^(200|304)$'; then
    ok "Frontend ready:   http://127.0.0.1:5173"
    break
  fi
  if ! kill -0 "${FRONTEND_PID}" 2>/dev/null; then
    err "Frontend process died. Tail of ${FRONTEND_LOG}:"
    tail -n 40 "${FRONTEND_LOG}" || true
    exit 1
  fi
  sleep 0.5
done

# --- summary ----------------------------------------------------------------

echo
ok "Both services are up."
echo
printf '  Backend  : \033[1;32mhttp://127.0.0.1:8000\033[0m  (mode=%s)\n' "${FSI_AGENT_MODE}"
printf '  Frontend : \033[1;32mhttp://127.0.0.1:5173\033[0m\n'
echo
printf '  Logs     : \033[0;36m%s\033[0m and \033[0;36m%s\033[0m\n' "${BACKEND_LOG}" "${FRONTEND_LOG}"
echo
info "Press Ctrl+C to stop both services."

# --- tail logs in foreground -----------------------------------------------

tail -n +1 -F "${BACKEND_LOG}" "${FRONTEND_LOG}" &
TAIL_PID=$!
wait "${TAIL_PID}" 2>/dev/null || true
