from __future__ import annotations

from pathlib import Path

import pytest


@pytest.mark.asyncio
async def test_session_endpoints_round_trip(
    async_client,
    auth_headers: dict[str, str],
    fixture_root: Path,
) -> None:
    fixture = fixture_root / "images" / "camera_like.jpg"
    payload = {
        "original_filename": fixture.name,
        "storage_bucket": "local",
        "storage_path": str(fixture),
        "media_kind": "image",
        "mime_type": "image/jpeg",
        "size_bytes": fixture.stat().st_size,
    }

    create_response = await async_client.post("/sessions", headers=auth_headers, json=payload)
    assert create_response.status_code == 201
    session_id = create_response.json()["session"]["id"]

    list_response = await async_client.get("/sessions", headers=auth_headers)
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1

    detail_response = await async_client.get(f"/sessions/{session_id}", headers=auth_headers)
    assert detail_response.status_code == 200
    assert detail_response.json()["id"] == session_id

    status_response = await async_client.get(
        f"/sessions/{session_id}/status",
        headers=auth_headers,
    )
    assert status_response.status_code == 200
    assert status_response.json()["session"]["id"] == session_id

    results_response = await async_client.get(
        f"/sessions/{session_id}/results",
        headers=auth_headers,
    )
    assert results_response.status_code == 200
    assert results_response.json()["session"]["id"] == session_id
