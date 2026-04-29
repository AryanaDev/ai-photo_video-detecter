#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/local_runtime.sh"
ensure_local_runtime

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_PORT="${API_PORT:-8000}"
API_HOST="${API_HOST:-0.0.0.0}"
BACKEND_ONLY="false"

for arg in "$@"; do
  case "$arg" in
    --backend-only)
      BACKEND_ONLY="true"
      ;;
    *)
      echo "Unknown argument: $arg" >&2
      echo "Supported flags: --backend-only" >&2
      exit 1
      ;;
  esac
done

need_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing required command: $1" >&2
    exit 1
  fi
}

need_cmd curl

cd "$REPO_ROOT"

if [ ! -d node_modules ]; then
  echo "node_modules missing; running bootstrap once..."
  ./scripts/bootstrap.sh
fi

if ! "$PYTHON_BIN" -c "import fastapi, uvicorn" >/dev/null 2>&1; then
  echo "Python API dependencies missing; running bootstrap once..."
  ./scripts/bootstrap.sh
fi

LAN_IP="$("$PYTHON_BIN" scripts/detect_lan_ip.py)"
"$PYTHON_BIN" scripts/prepare_mobile_env.py --api-port "$API_PORT" --lan-ip "$LAN_IP"
MOBILE_LOCAL_DEV_MODE="$(grep '^EXPO_PUBLIC_LOCAL_DEV_MODE=' apps/mobile/.env | cut -d= -f2 | tr '[:upper:]' '[:lower:]')"

if [ "$BACKEND_ONLY" = "true" ]; then
  "$PYTHON_BIN" scripts/check_env.py --write-missing --mode backend --api-port "$API_PORT"
else
  if ! "$PYTHON_BIN" scripts/check_env.py --write-missing --mode phone --api-port "$API_PORT"; then
    echo
    echo "Full iPhone upload testing is blocked until the missing Supabase values are filled."
    echo "If you want to verify just the local backend first, run:"
    echo "  ./scripts/dev_up.sh --backend-only"
    exit 1
  fi
fi

mkdir -p tmp
BACKEND_LOG="tmp/dev-api.log"

cleanup() {
  if [ -n "${BACKEND_PID:-}" ] && kill -0 "$BACKEND_PID" >/dev/null 2>&1; then
    kill "$BACKEND_PID" >/dev/null 2>&1 || true
    wait "$BACKEND_PID" 2>/dev/null || true
  fi
}

trap cleanup EXIT INT TERM

echo "Starting backend on ${API_HOST}:${API_PORT}..."
API_HOST="$API_HOST" API_PORT="$API_PORT" ./scripts/run-api.sh >"$BACKEND_LOG" 2>&1 &
BACKEND_PID="$!"

HEALTH_URL="http://127.0.0.1:${API_PORT}/health"
for _ in $(seq 1 40); do
  if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

if ! curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
  echo "Backend failed to become healthy at $HEALTH_URL" >&2
  echo "Last backend log lines:" >&2
  tail -n 50 "$BACKEND_LOG" >&2 || true
  exit 1
fi

echo
echo "Local test runner is ready."
echo "Detected LAN IP: $LAN_IP"
echo "Backend LAN URL: http://${LAN_IP}:${API_PORT}"
echo "Backend health URL: http://${LAN_IP}:${API_PORT}/health"
echo "Backend log: $BACKEND_LOG"

if [ "$BACKEND_ONLY" = "true" ]; then
  echo
  echo "Backend-only mode is running."
  echo "Press Ctrl+C to stop the backend."
  wait "$BACKEND_PID"
  exit 0
fi

echo
echo "Starting Expo in LAN mode..."
echo "When the QR code appears:"
echo "1. Open Expo Go on your iPhone."
echo "2. Scan the QR code."
if [ "$MOBILE_LOCAL_DEV_MODE" = "true" ]; then
  echo "3. Enter local test mode in the app if prompted."
  echo "4. Pick a real photo or video from the iPhone library."
else
  echo "3. Sign in with your Supabase test account."
  echo "4. Upload a real photo, an AI image, or a screen recapture."
fi
echo

EXPO_PUBLIC_API_BASE_URL="http://${LAN_IP}:${API_PORT}" ./scripts/run-mobile.sh
