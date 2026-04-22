from __future__ import annotations

from pathlib import Path

import pytest

from app.models.domain import CurrentUser, LayerKey
from app.repositories.in_memory import InMemoryAnalysisRepository
from app.schemas.api import CreateSessionRequest
from app.services.observability import Observability
from app.services.pipeline.orchestrator import AnalysisOrchestrator
from app.services.scoring.config import get_scoring_config
from app.services.scoring.engine import ScoringEngine
from app.services.storage import MediaStorageService


@pytest.mark.asyncio
async def test_pipeline_smoke_runs_all_layers(
    fixture_root: Path,
    repository: InMemoryAnalysisRepository,
    test_settings,
) -> None:
    orchestrator = AnalysisOrchestrator(
        settings=test_settings,
        repository=repository,
        storage=MediaStorageService(test_settings),
        scoring_engine=ScoringEngine(get_scoring_config(test_settings)),
        observability=Observability(test_settings),
    )
    user = CurrentUser(id="pipeline-user", email="pipeline@example.com")
    fixture = fixture_root / "videos" / "demo_clip.mp4"

    created = await repository.create_session(
        user,
        CreateSessionRequest(
            original_filename=fixture.name,
            storage_bucket="local",
            storage_path=str(fixture),
            media_kind="video",
            mime_type="video/mp4",
            size_bytes=fixture.stat().st_size,
        ),
    )

    await orchestrator.run_session(created.session.id)
    results = await repository.get_results(user, created.session.id)
    layer_keys = {item.layer_key for item in results.layer_results}

    assert results.session.session.trust_score is not None
    assert results.session.session.summary
    assert LayerKey.L1_METADATA in layer_keys
    assert LayerKey.L2_VISUAL in layer_keys
    assert LayerKey.L3_PHYSICS in layer_keys
    assert LayerKey.L4_PROVENANCE in layer_keys
    assert LayerKey.L5_AUDIO in layer_keys
    assert LayerKey.L6_SCORING in layer_keys
    assert results.timeline


@pytest.mark.asyncio
async def test_pipeline_missing_local_file_marks_session_failed(
    repository: InMemoryAnalysisRepository,
    test_settings,
) -> None:
    orchestrator = AnalysisOrchestrator(
        settings=test_settings,
        repository=repository,
        storage=MediaStorageService(test_settings),
        scoring_engine=ScoringEngine(get_scoring_config(test_settings)),
        observability=Observability(test_settings),
    )
    user = CurrentUser(id="pipeline-user", email="pipeline@example.com")

    created = await repository.create_session(
        user,
        CreateSessionRequest(
            original_filename="missing.jpg",
            storage_bucket="local",
            storage_path="/definitely/missing.jpg",
            media_kind="image",
            mime_type="image/jpeg",
            size_bytes=123,
        ),
    )

    await orchestrator.run_session(created.session.id)
    results = await repository.get_results(user, created.session.id)

    assert results.session.session.status.value == "failed"
    assert results.session.session.summary is not None
    assert "Pipeline dependency failed with HTTP 404" in results.session.session.summary
