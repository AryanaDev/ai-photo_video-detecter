from __future__ import annotations

from app.models.domain import ResultsBundle, SessionAggregate
from app.schemas.api import (
    AnalysisResultsResponse,
    ContradictionItemResponse,
    CreateSessionResponse,
    EvidenceItemResponse,
    LayerResultResponse,
    MediaAssetResponse,
    SessionResponse,
    SessionStatusResponse,
    TimelineResponse,
)


def serialize_session(aggregate: SessionAggregate) -> SessionResponse:
    return SessionResponse(
        id=aggregate.session.id,
        user_id=aggregate.session.user_id,
        status=aggregate.session.status,
        verdict_label=aggregate.session.verdict_label,
        trust_score=aggregate.session.trust_score,
        summary=aggregate.session.summary,
        report_json=aggregate.session.report_json,
        created_at=aggregate.session.created_at,
        updated_at=aggregate.session.updated_at,
        started_at=aggregate.session.started_at,
        completed_at=aggregate.session.completed_at,
        progress_percent=aggregate.session.progress_percent,
        media_asset=MediaAssetResponse(
            id=aggregate.media_asset.id,
            original_filename=aggregate.media_asset.original_filename,
            storage_bucket=aggregate.media_asset.storage_bucket,
            storage_path=aggregate.media_asset.storage_path,
            preview_storage_path=aggregate.media_asset.preview_storage_path,
            media_kind=aggregate.media_asset.media_kind,
            mime_type=aggregate.media_asset.mime_type,
            size_bytes=aggregate.media_asset.size_bytes,
            sha256=aggregate.media_asset.sha256,
            extension=aggregate.media_asset.extension,
        ),
    )


def serialize_create_session(aggregate: SessionAggregate) -> CreateSessionResponse:
    return CreateSessionResponse(session=serialize_session(aggregate))


def serialize_status(bundle: ResultsBundle) -> SessionStatusResponse:
    return SessionStatusResponse(
        session=serialize_session(bundle.session),
        timeline=[TimelineResponse.model_validate(item) for item in bundle.timeline],
    )


def serialize_results(bundle: ResultsBundle) -> AnalysisResultsResponse:
    return AnalysisResultsResponse(
        session=serialize_session(bundle.session),
        layers=[LayerResultResponse.model_validate(item) for item in bundle.layer_results],
        evidence_items=[
            EvidenceItemResponse.model_validate(item) for item in bundle.evidence_items
        ],
        contradiction_items=[
            ContradictionItemResponse.model_validate(item) for item in bundle.contradiction_items
        ],
        timeline=[TimelineResponse.model_validate(item) for item in bundle.timeline],
    )
