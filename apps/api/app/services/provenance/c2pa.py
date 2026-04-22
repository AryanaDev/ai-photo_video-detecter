from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any


def inspect_c2pa(path: Path) -> dict[str, Any]:
    tool = shutil.which("c2patool") or shutil.which("c2pa")
    if not tool:
        return {
            "status": "unsupported",
            "manifest_status": "unsupported",
            "summary": "No C2PA verification tool is installed.",
        }

    commands = [
        [tool, "--detailed", str(path)],
        [tool, str(path)],
    ]
    for command in commands:
        process = subprocess.run(command, capture_output=True, text=True, check=False)
        output = f"{process.stdout}\n{process.stderr}".lower()
        if "manifest" in output and "assertion" in output and process.returncode == 0:
            return {
                "status": "completed",
                "manifest_status": "verified",
                "summary": "Signed provenance manifest detected and parsed.",
                "raw_output_excerpt": output[:500],
            }
        if "no manifest" in output or "not found" in output or "claim not found" in output:
            return {
                "status": "completed",
                "manifest_status": "not_present",
                "summary": "C2PA tooling ran, but no signed manifest was present.",
            }

    return {
        "status": "warning",
        "manifest_status": "unsupported",
        "summary": "C2PA tooling was present but did not return a parseable result.",
    }
