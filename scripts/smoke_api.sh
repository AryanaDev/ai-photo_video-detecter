#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/local_runtime.sh"
ensure_local_runtime

"$PYTHON_BIN" "$(dirname "$0")/verify_backend.py"
