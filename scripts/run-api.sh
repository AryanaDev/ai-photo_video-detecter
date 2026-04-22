#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/local_runtime.sh"
ensure_local_runtime

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_HOST="${API_HOST:-0.0.0.0}"
API_PORT="${API_PORT:-8000}"

cd "$REPO_ROOT"
"$PYTHON_BIN" scripts/check_env.py --write-missing --mode backend --api-port "$API_PORT" --quiet >/dev/null || true

BACKEND_MODE="$(
  PYTHONPATH="$REPO_ROOT/scripts" "$PYTHON_BIN" - <<'PY'
from pathlib import Path

from local_dev_utils import is_configured_value, load_env_file

env_path = Path("apps/api/.env")
values = load_env_file(env_path)
backend_ready = (
    is_configured_value(values.get("SUPABASE_URL"))
    and is_configured_value(values.get("SUPABASE_ANON_KEY"))
    and is_configured_value(values.get("SUPABASE_SERVICE_ROLE_KEY"))
)
print("supabase" if backend_ready else "in-memory")
PY
)"

if [ "$BACKEND_MODE" = "in-memory" ]; then
  echo "Starting backend in in-memory/dev mode."
  export API_ALLOW_DEV_AUTH_BYPASS="${API_ALLOW_DEV_AUTH_BYPASS:-true}"
  export SUPABASE_URL=""
  export SUPABASE_ANON_KEY=""
  export SUPABASE_SERVICE_ROLE_KEY=""
else
  echo "Starting backend with Supabase-backed persistence."
fi

cd "$REPO_ROOT/apps/api"
exec "$PYTHON_BIN" -m uvicorn app.main:app --reload --host "$API_HOST" --port "$API_PORT"
