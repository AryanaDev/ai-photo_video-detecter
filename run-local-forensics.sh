#!/usr/bin/env bash
set -u

ROOT="/home/xops/Desktop/R1/R1"
cd "$ROOT" || exit 1

echo "== Project root =="
pwd

if [ ! -f package.json ]; then
  echo "FAIL: package.json not found"
  exit 1
fi

echo
echo "== Load env =="
if [ -f .env ]; then
  set -a
  . ./.env
  set +a
  echo "Loaded root .env"
else
  echo "No root .env found"
fi

if [ -f apps/mobile/.env ]; then
  set -a
  . ./apps/mobile/.env
  set +a
  echo "Loaded apps/mobile/.env"
fi

echo
echo "== Node/npm =="
node -v || exit 1
npm -v || exit 1

echo
echo "== Kill busy ports =="
for port in 3000 8081; do
  pid="$(lsof -ti tcp:$port || true)"
  if [ -n "$pid" ]; then
    echo "Killing port $port: $pid"
    kill -9 $pid || true
  else
    echo "Port $port is free"
  fi
done

echo
echo "== Install root deps =="
if [ -f package-lock.json ]; then
  npm ci
else
  npm install
fi

echo
echo "== Env check =="
export FORENSICS_MODEL_VERSION="${FORENSICS_MODEL_VERSION:-forensics-v3}"

missing_env=0
for v in \
  SUPABASE_URL \
  SUPABASE_SERVICE_ROLE_KEY \
  SUPABASE_ANON_KEY \
  EXPO_PUBLIC_SUPABASE_URL \
  EXPO_PUBLIC_SUPABASE_ANON_KEY \
  EXPO_PUBLIC_API_BASE_URL
do
  if [ -z "${!v:-}" ]; then
    echo "MISSING_ENV: $v"
    missing_env=1
  else
    echo "OK_ENV: $v"
  fi
done

if [ "$missing_env" -eq 1 ]; then
  echo "WARN: missing env vars. Continuing so we can see the real next error."
fi

echo
echo "== Root package scripts =="
node -e "console.log(JSON.stringify(require('./package.json').scripts || {}, null, 2))"

echo
echo "== Mobile package scripts =="
if [ -f apps/mobile/package.json ]; then
  node -e "console.log(JSON.stringify(require('./apps/mobile/package.json').scripts || {}, null, 2))"
fi

echo
echo "== Locate tests =="
find . -type f \( \
  -name "fusionEngine.test.ts" -o \
  -name "contradictions.test.ts" -o \
  -name "mockAnalyzerOutputs.test.ts" \
\) -not -path "*/node_modules/*" -print

TEST_FILES="$(find . -type f \( \
  -name "fusionEngine.test.ts" -o \
  -name "contradictions.test.ts" -o \
  -name "mockAnalyzerOutputs.test.ts" \
\) -not -path "*/node_modules/*" -print)"

echo
echo "== Targeted Vitest tests =="
if [ -n "$TEST_FILES" ]; then
  npx vitest run $TEST_FILES
else
  echo "FAIL: targeted test files not found"
  exit 1
fi

if [ "$?" -ne 0 ]; then
  echo "FAIL: tests failed"
  exit 1
fi

echo "PASS: tests passed"

echo
echo "== Supabase db push =="
if command -v supabase >/dev/null 2>&1; then
  supabase db push
  if [ "$?" -ne 0 ]; then
    echo "WARN: supabase db push failed. Continuing to app startup."
  else
    echo "PASS: supabase db push succeeded"
  fi
else
  echo "WARN: Supabase CLI not installed. Continuing to app startup."
fi

has_script() {
  local dir="$1"
  local script="$2"
  node - "$dir/package.json" "$script" <<'NODE'
const pkgPath = process.argv[2];
const script = process.argv[3];
const pkg = require(pkgPath);
process.exit(pkg.scripts && pkg.scripts[script] ? 0 : 1);
NODE
}

echo
echo "== Detect backend command =="

BACKEND_CMD=""

for script in backend api dev:api server; do
  if has_script "$ROOT" "$script"; then
    BACKEND_CMD="cd '$ROOT' && npm run $script -- --host 0.0.0.0 --port 3000"
    break
  fi
done

if [ -z "$BACKEND_CMD" ]; then
  echo "FAIL: no backend script found in root package.json"
  echo "Expected one of: backend, api, dev:api, server"
  exit 1
fi

echo "Backend command: $BACKEND_CMD"

echo
echo "== Detect frontend command =="

FRONTEND_CMD=""

if [ -f "$ROOT/apps/mobile/package.json" ]; then
  for script in web dev start; do
    if has_script "$ROOT/apps/mobile" "$script"; then
      if [ "$script" = "start" ]; then
        FRONTEND_CMD="cd '$ROOT/apps/mobile' && npm run start -- --web --host 0.0.0.0 --port 8081"
      else
        FRONTEND_CMD="cd '$ROOT/apps/mobile' && npm run $script -- --host 0.0.0.0 --port 8081"
      fi
      break
    fi
  done
fi

if [ -z "$FRONTEND_CMD" ]; then
  FRONTEND_CMD="cd '$ROOT/apps/mobile' && npx expo start --web --host 0.0.0.0 --port 8081"
fi

echo "Frontend command: $FRONTEND_CMD"

echo
echo "== Start backend =="
bash -lc "$BACKEND_CMD" &
BACKEND_PID=$!

sleep 6

if ! kill -0 "$BACKEND_PID" >/dev/null 2>&1; then
  echo "FAIL: backend exited immediately"
  wait "$BACKEND_PID"
  exit 1
fi

echo "PASS: backend process running"
echo "Backend PID: $BACKEND_PID"
echo "Backend URL: http://localhost:3000"

echo
echo "== Start frontend =="
bash -lc "$FRONTEND_CMD" &
FRONTEND_PID=$!

sleep 8

if ! kill -0 "$FRONTEND_PID" >/dev/null 2>&1; then
  echo "FAIL: frontend exited immediately"
  wait "$FRONTEND_PID"
  kill "$BACKEND_PID" >/dev/null 2>&1 || true
  exit 1
fi

echo "PASS: frontend process running"
echo "Frontend PID: $FRONTEND_PID"
echo "Frontend URL: http://localhost:8081"

echo
echo "== RUNNING =="
echo "Backend:  http://localhost:3000"
echo "Frontend: http://localhost:8081"
echo
echo "Press Ctrl+C to stop both."

trap 'echo; echo "Stopping..."; kill "$BACKEND_PID" "$FRONTEND_PID" >/dev/null 2>&1 || true; exit 0' INT TERM

wait
