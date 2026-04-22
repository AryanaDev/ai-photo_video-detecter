#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/local_runtime.sh"
ensure_local_runtime

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

cd "$REPO_ROOT/apps/mobile"
exec "$PNPM_BIN" exec expo start --lan
