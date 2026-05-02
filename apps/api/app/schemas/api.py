from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.domain import (
    EvidenceSignal,
    LayerKey,
    LayerStatus,
    MediaKind,
    SessionStatus,
    Severity,
    TimelineStatus,
    VerdictLabel,
)


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CreateSessionRequest(ApiModel):
    original_filename: str
    storage_bucket: str
    storage_path: str
    media_kind: MediaKind
    mime_type: str
    size_bytes: int


class MediaAssetResponse(ApiModel):
    id: str
    original_filename: str
    storage_bucket: str
    storage_path: str
    preview_storage_path: str | None = None
    media_kind: MediaKind
    mime_type: str
    size_bytes: int
    sha256: str | None
    extension: str | None = None


class SessionResponse(ApiModel):
    id: str
    user_id: str
    status: SessionStatus
    verdict_label: VerdictLabel | None
    trust_score: int | None
    summary: str | None
    report_json: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    progress_percent: int
    media_asset: MediaAssetResponse


class CreateSessionResponse(ApiModel):
    session: SessionResponse


class UploadSessionResponse(ApiModel):
    session: SessionResponse
    accepted: bool


class AnalyzeMediaRequest(ApiModel):
    media_asset_id: str


class AnalyzeMediaResponse(ApiModel):
    session: SessionResponse
    result: dict[str, Any] | None = None
    cached: bool = False
    in_flight: bool = False


class EvidenceItemResponse(ApiModel):
    id: str
    layer_key: LayerKey
    title: str
    detail: str
    severity: Severity
    signal: EvidenceSignal
    metric_value: float | None
    created_at: datetime


class ContradictionItemResponse(ApiModel):
    id: str
    title: str
    detail: str
    severity: Severity
    impacted_layers: list[LayerKey]
    created_at: datetime


class LayerResultResponse(ApiModel):
    id: str
    session_id: str
    layer_key: LayerKey
    status: LayerStatus
    summary: str
    score_contribution: float
    confidence: float
    warnings: list[str]
    details: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class TimelineResponse(ApiModel):
    id: str
    stage: str
    status: TimelineStatus
    message: str
    progress_percent: int
    started_at: datetime | None
    completed_at: datetime | None


class SessionStatusResponse(ApiModel):
    session: SessionResponse
    timeline: list[TimelineResponse]


class AnalysisResultsResponse(ApiModel):
    session: SessionResponse
    layers: list[LayerResultResponse]
    evidence_items: list[EvidenceItemResponse]
    contradiction_items: list[ContradictionItemResponse]
    timeline: list[TimelineResponse]


class StartSessionResponse(ApiModel):
    accepted: bool
    session_id: str
    status: SessionStatus


class HealthResponse(ApiModel):
    ok: bool
    environment: str
