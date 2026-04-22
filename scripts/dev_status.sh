#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/local_runtime.sh"
ensure_local_runtime

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_PORT="${API_PORT:-8000}"

cd "$REPO_ROOT"
"$PYTHON_BIN" scripts/check_env.py --write-missing --api-port "$API_PORT" --check-backend
