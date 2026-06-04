#!/usr/bin/env bash
# load_env.sh
# Sources the .env file at the repo root into the current shell.
# Usage: source scripts/load_env.sh
#
# Rules:
#   - Lines starting with `#` and blank lines are ignored.
#   - `KEY=VALUE` sets KEY in the environment.
#   - Surrounding single or double quotes on VALUE are stripped.
#   - Inline comments after `#` (with at least one whitespace before #) are stripped.
#   - Existing process environment always wins over .env (no clobber).
#   - `export` is applied for every loaded KEY.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${REPO_ROOT}/.env"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[load_env] No .env file at ${ENV_FILE} (skipping)"
  return 0 2>/dev/null || exit 0
fi

echo "[load_env] Loading ${ENV_FILE}"

# Strip CR, then iterate non-empty, non-comment lines.
while IFS= read -r raw || [[ -n "${raw}" ]]; do
  # Remove trailing CR (Windows line endings).
  line="${raw%$'\r'}"
  # Trim leading whitespace.
  line="${line#"${line%%[![:space:]]*}"}"
  # Skip blanks and comments.
  [[ -z "${line}" || "${line:0:1}" == "#" ]] && continue

  # Must look like KEY=... with a valid identifier.
  if [[ ! "${line}" =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
    echo "[load_env] skipping malformed line: ${line}" >&2
    continue
  fi
  key="${BASH_REMATCH[1]}"
  value="${BASH_REMATCH[2]}"

  # Strip an inline comment (# must be preceded by whitespace, not inside quotes).
  # Conservative approach: only strip `#` after whitespace.
  if [[ "${value}" =~ ^(.*[^[:space:]])[[:space:]]+#.*$ ]]; then
    value="${BASH_REMATCH[1]}"
  fi

  # Strip surrounding single or double quotes.
  if [[ "${#value}" -ge 2 ]]; then
    first="${value:0:1}"
    last="${value: -1}"
    if [[ "${first}" == '"' && "${last}" == '"' ]] || \
       [[ "${first}" == "'" && "${last}" == "'" ]]; then
      value="${value:1:${#value}-2}"
    fi
  fi

  # Process env wins.
  if [[ -n "${!key+x}" ]]; then
    continue
  fi

  export "${key}=${value}"
  preview="${value}"
  [[ "${#preview}" -gt 40 ]] && preview="${preview:0:37}..."
  echo "[load_env] ${key}=${preview}"
done < "${ENV_FILE}"

export REPO_ROOT
export ENV_FILE
