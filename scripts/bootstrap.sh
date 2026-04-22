#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/local_runtime.sh"
ensure_local_runtime

"$PNPM_BIN" install
cd apps/api
"$PYTHON_BIN" -m pip install -e ".[dev]"
