#!/usr/bin/env bash
set -euo pipefail

source "$(dirname "$0")/local_runtime.sh"
ensure_local_runtime

"$PYTHON_BIN" "$(dirname "$0")/validate_migration.py"
"$PYTHON_BIN" "$(dirname "$0")/verify_backend.py"

cd "$(dirname "$0")/../apps/api"
"$PYTHON_BIN" -m pytest
"$PYTHON_BIN" -m ruff check app tests

cd ../mobile
"$PNPM_BIN" typecheck
EXPO_PUBLIC_SUPABASE_URL="https://example.supabase.co" \
EXPO_PUBLIC_SUPABASE_ANON_KEY="test-anon" \
EXPO_PUBLIC_API_BASE_URL="http://127.0.0.1:8012" \
"$PNPM_BIN" exec expo export --platform ios --output-dir dist-export
