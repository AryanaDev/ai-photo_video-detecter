from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any


PROVENANCE_MARKERS = (
    b"c2pa",
    b"jumb",
    b"manifeststore",
    b"assertionstore",
    b"application/c2pa",
    b"urn:c2pa:",
)


def _scan_for_markers(path: Path) -> dict[str, Any]:
    try:
        payload = path.read_bytes().lower()
    except OSError as exc:
        return {
            "status": "warning",
            "manifest_status": "warning",
            "summary": f"Could not inspect the file for embedded provenance markers: {exc}",
            "marker_hits": [],
        }

    hits = sorted(
        {
            marker.decode("utf-8", errors="ignore")
            for marker in PROVENANCE_MARKERS
            if marker in payload
        }
    )
    if hits:
        return {
            "status": "completed",
            "manifest_status": "present_unverified",
            "summary": "Embedded provenance-style markers were found, but no verifier is available.",
            "marker_hits": hits,
        }

    return {
        "status": "completed",
        "manifest_status": "not_present",
        "summary": "No C2PA/JUMBF provenance markers were found in the file payload.",
        "marker_hits": [],
    }


def _run_c2pa_tool(tool: str, path: Path) -> dict[str, Any] | None:
    commands = [
        [tool, "--detailed", str(path)],
        [tool, str(path)],
    ]
    for command in commands:
        process = subprocess.run(command, capture_output=True, text=True, check=False)
        output = f"{process.stdout}\n{process.stderr}".strip()
        lowered = output.lower()
        if "manifest" in lowered and "assertion" in lowered and process.returncode == 0:
            return {
                "status": "completed",
                "manifest_status": "verified",
                "summary": "Signed provenance manifest detected and parsed successfully.",
                "raw_output_excerpt": output[:1000],
            }
        if any(
            token in lowered
            for token in (
                "no manifest",
                "not found",
                "claim not found",
                "ingredient not found",
            )
        ):
            return {
                "status": "completed",
                "manifest_status": "not_present",
                "summary": "C2PA tooling ran successfully, but no signed manifest was present.",
                "raw_output_excerpt": output[:1000],
            }
        if process.returncode == 0 and "c2pa" in lowered:
            return {
                "status": "warning",
                "manifest_status": "present_unverified",
                "summary": "Provenance tooling found C2PA-related output, but local verification was inconclusive.",
                "raw_output_excerpt": output[:1000],
            }
    return None


def inspect_c2pa(path: Path) -> dict[str, Any]:
    tool = shutil.which("c2patool") or shutil.which("c2pa")
    marker_scan = _scan_for_markers(path)
    if not tool:
        return {
            **marker_scan,
            "tool": None,
            "tooling_status": "marker_scan_only",
        }

    tool_result = _run_c2pa_tool(tool, path)
    if tool_result:
        return {
            **tool_result,
            "tool": Path(tool).name,
            "tooling_status": "verified_with_cli",
            "marker_hits": marker_scan.get("marker_hits", []),
        }

    if marker_scan["manifest_status"] == "present_unverified":
        return {
            **marker_scan,
            "tool": Path(tool).name,
            "tooling_status": "cli_inconclusive_marker_scan_positive",
        }

    return {
        "status": "warning",
        "manifest_status": "warning",
        "summary": "Provenance tooling was present but did not return a parseable result.",
        "tool": Path(tool).name,
        "tooling_status": "cli_unparseable",
        "marker_hits": marker_scan.get("marker_hits", []),
    }
