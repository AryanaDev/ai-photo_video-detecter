#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/local_runtime.sh"
ensure_local_runtime

cd "$(dirname "$0")/../apps/api"
"$PYTHON_BIN" -m pytest
"$PYTHON_BIN" -m ruff check app tests

cd ../..
"$PNPM_BIN" --filter @forensic-trust/mobile typecheck
