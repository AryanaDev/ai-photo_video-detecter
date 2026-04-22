from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx


REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "apps" / "api"
FIXTURE_DIR = REPO_ROOT / "fixtures"
USER_ID = "verifier"


def wait_for_port(host: str, port: int, *, timeout_seconds: float = 20.0) -> None:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        with socket.socket() as probe:
            probe.settimeout(0.5)
            if probe.connect_ex((host, port)) == 0:
                return
        time.sleep(0.2)
    raise RuntimeError(f"Timed out waiting for {host}:{port}")


def poll_terminal_session(
    client: httpx.Client,
    session_id: str,
    *,
    timeout_seconds: float = 20.0,
) -> dict:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        response = client.get(f"/sessions/{session_id}/status", headers={"x-dev-user-id": USER_ID})
        response.raise_for_status()
        payload = response.json()
        if payload["session"]["status"] in {"completed", "warning", "failed"}:
            return payload
        time.sleep(0.25)
    raise RuntimeError(f"Session {session_id} did not reach a terminal state in time")


def create_session(client: httpx.Client, payload: dict) -> str:
    response = client.post("/sessions", headers={"x-dev-user-id": USER_ID}, json=payload)
    response.raise_for_status()
    return response.json()["session"]["id"]


def assert_result_shape(payload: dict) -> None:
    assert "session" in payload
    assert "layers" in payload
    assert "evidence_items" in payload
    assert "contradiction_items" in payload
    assert "timeline" in payload


def main() -> None:
    with TemporaryDirectory(prefix="forensic-trust-verify-") as temp_dir:
        workdir_root = Path(temp_dir) / "session-workdirs"
        invalid_path = Path(temp_dir) / "not-media.txt"
        invalid_path.write_text("not actually image or video content", encoding="utf-8")

        port = 8012
        env = os.environ.copy()
        env.update(
            {
                "API_ALLOW_DEV_AUTH_BYPASS": "true",
                "APP_ENV": "verification",
                "SESSION_WORKDIR_ROOT": str(workdir_root),
                "SUPABASE_URL": "",
                "SUPABASE_ANON_KEY": "",
                "SUPABASE_SERVICE_ROLE_KEY": "",
            }
        )

        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=API_DIR,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        logs: list[str] = []
        try:
            wait_for_port("127.0.0.1", port)
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10.0) as client:
                health = client.get("/health")
                health.raise_for_status()
                assert health.json()["ok"] is True

                unauth = client.post(
                    "/sessions",
                    json={
                        "original_filename": "unauth.jpg",
                        "storage_bucket": "local",
                        "storage_path": str(FIXTURE_DIR / "images" / "camera_like.jpg"),
                        "media_kind": "image",
                        "mime_type": "image/jpeg",
                        "size_bytes": (FIXTURE_DIR / "images" / "camera_like.jpg").stat().st_size,
                    },
                )
                assert unauth.status_code == 401

                image_fixture = FIXTURE_DIR / "images" / "camera_like.jpg"
                video_fixture = FIXTURE_DIR / "videos" / "demo_clip.mp4"

                image_session = create_session(
                    client,
                    {
                        "original_filename": image_fixture.name,
                        "storage_bucket": "local",
                        "storage_path": str(image_fixture),
                        "media_kind": "image",
                        "mime_type": "image/jpeg",
                        "size_bytes": image_fixture.stat().st_size,
                    },
                )
                list_response = client.get("/sessions", headers={"x-dev-user-id": USER_ID})
                list_response.raise_for_status()
                assert any(item["id"] == image_session for item in list_response.json())

                detail_response = client.get(
                    f"/sessions/{image_session}",
                    headers={"x-dev-user-id": USER_ID},
                )
                detail_response.raise_for_status()
                assert detail_response.json()["id"] == image_session

                start_response = client.post(
                    f"/sessions/{image_session}/start",
                    headers={"x-dev-user-id": USER_ID},
                )
                start_response.raise_for_status()
                image_status = poll_terminal_session(client, image_session)
                image_results = client.get(
                    f"/sessions/{image_session}/results",
                    headers={"x-dev-user-id": USER_ID},
                )
                image_results.raise_for_status()
                image_payload = image_results.json()
                assert_result_shape(image_payload)
                assert image_payload["session"]["media_asset"]["sha256"]
                assert image_payload["layers"]
                assert image_payload["timeline"]

                video_session = create_session(
                    client,
                    {
                        "original_filename": video_fixture.name,
                        "storage_bucket": "local",
                        "storage_path": str(video_fixture),
                        "media_kind": "video",
                        "mime_type": "video/mp4",
                        "size_bytes": video_fixture.stat().st_size,
                    },
                )
                client.post(
                    f"/sessions/{video_session}/start",
                    headers={"x-dev-user-id": USER_ID},
                ).raise_for_status()
                video_status = poll_terminal_session(client, video_session)
                video_results = client.get(
                    f"/sessions/{video_session}/results",
                    headers={"x-dev-user-id": USER_ID},
                )
                video_results.raise_for_status()
                video_payload = video_results.json()
                assert_result_shape(video_payload)
                assert any(layer["layer_key"] == "l5_audio" for layer in video_payload["layers"])

                invalid_session = create_session(
                    client,
                    {
                        "original_filename": invalid_path.name,
                        "storage_bucket": "local",
                        "storage_path": str(invalid_path),
                        "media_kind": "image",
                        "mime_type": "image/jpeg",
                        "size_bytes": invalid_path.stat().st_size,
                    },
                )
                client.post(
                    f"/sessions/{invalid_session}/start",
                    headers={"x-dev-user-id": USER_ID},
                ).raise_for_status()
                invalid_status = poll_terminal_session(client, invalid_session)
                assert invalid_status["session"]["status"] == "failed"
                assert "Media validation failed" in (invalid_status["session"]["summary"] or "")

                missing_session = create_session(
                    client,
                    {
                        "original_filename": "missing.jpg",
                        "storage_bucket": "local",
                        "storage_path": str(Path(temp_dir) / "missing.jpg"),
                        "media_kind": "image",
                        "mime_type": "image/jpeg",
                        "size_bytes": 123,
                    },
                )
                client.post(
                    f"/sessions/{missing_session}/start",
                    headers={"x-dev-user-id": USER_ID},
                ).raise_for_status()
                missing_status = poll_terminal_session(client, missing_session)
                assert missing_status["session"]["status"] == "failed"
                assert "Pipeline dependency failed with HTTP 404" in (
                    missing_status["session"]["summary"] or ""
                )

                time.sleep(0.5)
                leftover_dirs = [item for item in workdir_root.glob("*") if item.is_dir()]
                assert not leftover_dirs, f"Expected workdir cleanup, found: {leftover_dirs}"

                report = {
                    "health": health.json(),
                    "image_session": {
                        "id": image_session,
                        "status": image_status["session"]["status"],
                        "verdict": image_payload["session"]["verdict_label"],
                        "trust_score": image_payload["session"]["trust_score"],
                        "layer_count": len(image_payload["layers"]),
                        "evidence_count": len(image_payload["evidence_items"]),
                        "contradiction_count": len(image_payload["contradiction_items"]),
                    },
                    "video_session": {
                        "id": video_session,
                        "status": video_status["session"]["status"],
                        "verdict": video_payload["session"]["verdict_label"],
                        "trust_score": video_payload["session"]["trust_score"],
                        "layer_count": len(video_payload["layers"]),
                        "evidence_count": len(video_payload["evidence_items"]),
                        "contradiction_count": len(video_payload["contradiction_items"]),
                    },
                    "invalid_session": {
                        "id": invalid_session,
                        "status": invalid_status["session"]["status"],
                        "summary": invalid_status["session"]["summary"],
                    },
                    "missing_session": {
                        "id": missing_session,
                        "status": missing_status["session"]["status"],
                        "summary": missing_status["session"]["summary"],
                    },
                    "cleanup_ok": True,
                }
                print(json.dumps(report, indent=2))
        finally:
            process.terminate()
            try:
                stdout, _ = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, _ = process.communicate(timeout=5)
            if stdout:
                logs.extend(stdout.splitlines())
            if process.returncode not in {0, -15}:
                print("\n".join(logs[-50:]), file=sys.stderr)


if __name__ == "__main__":
    main()
