from __future__ import annotations

import os
import shlex
import socket
import subprocess
from pathlib import Path


PLACEHOLDER_FRAGMENTS = (
    "your-project-id",
    "your-supabase",
    "your-lan-ip",
    "example.supabase.co",
    "your-supabase-anon-key",
    "your-supabase-service-role-key",
)


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def is_placeholder_value(value: str | None) -> bool:
    if value is None:
        return True
    normalized = value.strip().lower()
    if not normalized:
        return True
    return any(fragment in normalized for fragment in PLACEHOLDER_FRAGMENTS)


def is_configured_value(value: str | None) -> bool:
    return not is_placeholder_value(value)


def load_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in raw_line:
            continue
        key, value = raw_line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def ensure_env_file(env_path: Path, example_path: Path) -> bool:
    if env_path.exists():
        return False
    env_path.write_text(example_path.read_text(encoding="utf-8"), encoding="utf-8")
    return True


def upsert_env_values(path: Path, updates: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    seen: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            new_lines.append(line)
            continue
        key, _value = line.split("=", 1)
        key = key.strip()
        if key in updates:
            new_lines.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            new_lines.append(line)
    for key, value in updates.items():
        if key not in seen:
            new_lines.append(f"{key}={value}")
    path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")


def _command_output(command: list[str]) -> str | None:
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return None
    output = (completed.stdout or "").strip()
    return output or None


def detect_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            candidate = sock.getsockname()[0]
            if candidate and not candidate.startswith("127."):
                return candidate
    except OSError:
        pass

    for command in (
        ["ip", "route", "get", "1.1.1.1"],
        ["hostname", "-I"],
        ["ipconfig", "getifaddr", "en0"],
        ["ipconfig", "getifaddr", "en1"],
    ):
        output = _command_output(command)
        if not output:
            continue
        parts = output.replace("\n", " ").split()
        for part in parts:
            if _looks_like_ipv4(part) and not part.startswith("127."):
                return part

    ifconfig_output = _command_output(["ifconfig"])
    if ifconfig_output:
        for token in ifconfig_output.replace("\n", " ").split():
            if _looks_like_ipv4(token) and not token.startswith("127."):
                return token

    return "127.0.0.1"


def _looks_like_ipv4(value: str) -> bool:
    parts = value.split(".")
    if len(parts) != 4:
        return False
    try:
        return all(0 <= int(part) <= 255 for part in parts)
    except ValueError:
        return False


def shell_quote(value: str) -> str:
    return shlex.quote(value)


def env_var_from_process(name: str) -> str | None:
    value = os.environ.get(name)
    return value.strip() if value else None
