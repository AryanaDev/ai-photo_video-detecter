#!/usr/bin/env bash

runtime_repo_root() {
  local script_dir
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  cd "$script_dir/.." && pwd
}

can_run_python() {
  local candidate="$1"
  [ -x "$candidate" ] || return 1
  "$candidate" -c 'import sys; print(sys.executable)' >/dev/null 2>&1
}

can_run_pnpm() {
  local candidate="$1"
  [ -x "$candidate" ] || return 1
  "$candidate" --version >/dev/null 2>&1
}

resolve_python_bin() {
  local repo_root
  repo_root="$(runtime_repo_root)"
  local repo_python="$repo_root/.venv/bin/python3"
  if can_run_python "$repo_python"; then
    printf '%s\n' "$repo_python"
    return 0
  fi

  local system_python
  system_python="$(command -v python3 2>/dev/null || true)"
  if [ -n "$system_python" ] && can_run_python "$system_python"; then
    printf '%s\n' "$system_python"
    return 0
  fi

  local bundled_python="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
  if can_run_python "$bundled_python"; then
    printf '%s\n' "$bundled_python"
    return 0
  fi

  return 1
}

resolve_pnpm_bin() {
  local system_pnpm
  system_pnpm="$(command -v pnpm 2>/dev/null || true)"
  if [ -n "$system_pnpm" ] && can_run_pnpm "$system_pnpm"; then
    printf '%s\n' "$system_pnpm"
    return 0
  fi

  local bundled_pnpm="$HOME/.local/share/pnpm/pnpm"
  if can_run_pnpm "$bundled_pnpm"; then
    printf '%s\n' "$bundled_pnpm"
    return 0
  fi

  return 1
}

ensure_local_runtime() {
  PYTHON_BIN="$(resolve_python_bin)" || {
    echo "Missing required command: python3" >&2
    return 1
  }
  PNPM_BIN="$(resolve_pnpm_bin)" || {
    echo "Missing required command: pnpm" >&2
    return 1
  }
  export PYTHON_BIN PNPM_BIN
}
