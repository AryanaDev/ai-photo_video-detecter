from __future__ import annotations

from pathlib import Path

import pytest

from app.models.domain import CurrentUser, SessionStatus


@pytest.mark.asyncio
async def test_cached_final_report_returns_immediately(
    async_client,
    repository,
    auth_headers: dict[str, str],
    fixture_root: Path,
) -> None:
    user = CurrentUser(id="user-123", email="user@example.com")
    fixture = fixture_root / "images" / "camera_like.jpg"
    media_asset = await repository.create_or_reuse_media_asset(
        user,
        original_filename=fixture.name,
        storage_bucket="local",
        storage_path=str(fixture),
        preview_storage_path=None,
        media_kind="image",
        mime_type="image/jpeg",
        size_bytes=fixture.stat().st_size,
        sha256="cached-sha",
        extension="jpg",
    )
    pending = await repository.create_pending_report(user, media_asset.id, "forensics-v4")
    await repository.update_session_state(
        pending.session.id,
        status=SessionStatus.COMPLETED.value,
        progress_percent=100,
        verdict_label="likely_real",
        trust_score=88,
        summary="cached",
        completed=True,
        report_json={
            "verdict": "likely_real",
            "final_trust_score": 88,
            "ai_likelihood_score": 7,
            "human_score": 93,
            "real_score": 93,
            "human_origin_score": 93,
            "result_label": "Real / Human-Origin",
            "ai_likelihood_label": "Human / Real",
            "ai_likelihood_reason": "Strong camera provenance and sensor evidence support a real capture.",
            "confidence_label": "High",
        },
    )
    before_count = len(repository.sessions)

    response = await async_client.post(
        "/api/analyze-media",
        headers=auth_headers,
        json={"media_asset_id": media_asset.id},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["cached"] is True
    assert payload["result"]["verdict"] == "likely_real"
    assert payload["result"]["ai_likelihood_score"] == 7
    assert payload["result"]["human_score"] == 93
    assert payload["result"]["result_label"] == "Real / Human-Origin"
    assert len(repository.sessions) == before_count


@pytest.mark.asyncio
async def test_in_flight_report_returns_without_duplicate_analysis(
    async_client,
    repository,
    auth_headers: dict[str, str],
    fixture_root: Path,
) -> None:
    user = CurrentUser(id="user-123", email="user@example.com")
    fixture = fixture_root / "images" / "camera_like.jpg"
    media_asset = await repository.create_or_reuse_media_asset(
        user,
        original_filename=fixture.name,
        storage_bucket="local",
        storage_path=str(fixture),
        preview_storage_path=None,
        media_kind="image",
        mime_type="image/jpeg",
        size_bytes=fixture.stat().st_size,
        sha256="inflight-sha",
        extension="jpg",
    )
    pending = await repository.create_pending_report(user, media_asset.id, "forensics-v4")
    before_count = len(repository.sessions)

    response = await async_client.post(
        "/api/analyze-media",
        headers=auth_headers,
        json={"media_asset_id": media_asset.id},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["in_flight"] is True
    assert payload["session"]["id"] == pending.session.id
    assert len(repository.sessions) == before_count


@pytest.mark.asyncio
async def test_unauthorized_user_cannot_analyze_another_users_asset(
    async_client,
    repository,
    fixture_root: Path,
) -> None:
    owner = CurrentUser(id="owner-1", email="owner@example.com")
    fixture = fixture_root / "images" / "camera_like.jpg"
    media_asset = await repository.create_or_reuse_media_asset(
        owner,
        original_filename=fixture.name,
        storage_bucket="local",
        storage_path=str(fixture),
        preview_storage_path=None,
        media_kind="image",
        mime_type="image/jpeg",
        size_bytes=fixture.stat().st_size,
        sha256="owner-sha",
        extension="jpg",
    )

    response = await async_client.post(
        "/api/analyze-media",
        headers={"x-dev-user-id": "attacker-2"},
        json={"media_asset_id": media_asset.id},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_final_analysis_stores_report_json(
    async_client,
    repository,
    auth_headers: dict[str, str],
    fixture_root: Path,
) -> None:
    user = CurrentUser(id="user-123", email="user@example.com")
    fixture = fixture_root / "images" / "camera_like.jpg"
    media_asset = await repository.create_or_reuse_media_asset(
        user,
        original_filename=fixture.name,
        storage_bucket="local",
        storage_path=str(fixture),
        preview_storage_path=None,
        media_kind="image",
        mime_type="image/jpeg",
        size_bytes=fixture.stat().st_size,
        sha256="fresh-sha",
        extension="jpg",
    )

    response = await async_client.post(
        "/api/analyze-media",
        headers=auth_headers,
        json={"media_asset_id": media_asset.id},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["result"] is not None
    session_id = payload["session"]["id"]
    stored_session = repository.sessions[session_id]
    assert stored_session["report_json"] is not None
    assert isinstance(stored_session["report_json"]["ai_likelihood_score"], int)
    assert isinstance(stored_session["report_json"]["human_score"], int)
    assert stored_session["report_json"]["result_label"] in {
        "AI",
        "AI-like / Suspicious",
        "Real / Human-Origin",
    }
    assert stored_session["report_json"]["confidence_label"] in {"Low", "Medium", "High"}
    assert stored_session["report_json"]["ai_likelihood_label"]
    assert stored_session["report_json"]["ai_likelihood_reason"]
    assert (
        stored_session["report_json"]["ai_likelihood_score"]
        + stored_session["report_json"]["human_score"]
        == 100
    )
    assert "performance" in stored_session["report_json"]
    assert stored_session["report_json"]["performance"]["slowest_layer"]
    assert stored_session["report_json"]["binary_decision"] in {"ai", "real", "uncertain"}
    assert isinstance(stored_session["report_json"]["binary_confidence"], int)
    assert stored_session["report_json"]["binary_reason"]


@pytest.mark.asyncio
async def test_upload_session_validates_hashes_and_creates_deterministic_storage_path(
    async_client,
    auth_headers: dict[str, str],
    fixture_root: Path,
) -> None:
    fixture = fixture_root / "images" / "camera_like.jpg"
    with fixture.open("rb") as handle:
        response = await async_client.post(
            "/sessions/upload",
            headers=auth_headers,
            files={"file": (fixture.name, handle, "image/jpeg")},
        )

    assert response.status_code == 201
    payload = response.json()
    media_asset = payload["session"]["media_asset"]
    assert payload["accepted"] is True
    assert media_asset["sha256"]
    assert media_asset["sha256"] in media_asset["storage_path"]
    assert "/user-123/" in media_asset["storage_path"]
