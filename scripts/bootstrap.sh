#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/local_runtime.sh"
ensure_local_runtime

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [ ! -x "$REPO_ROOT/.venv/bin/python3" ]; then
  "$PYTHON_BIN" -m venv "$REPO_ROOT/.venv"
fi

PYTHON_BIN="$REPO_ROOT/.venv/bin/python3"
export PYTHON_BIN

"$PYTHON_BIN" -m pip install --upgrade pip setuptools wheel
"$PNPM_BIN" install --force
cd "$REPO_ROOT/apps/api"
"$PYTHON_BIN" -m pip install -e ".[dev]"
