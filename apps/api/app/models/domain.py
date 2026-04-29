from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MediaKind(str, Enum):
    IMAGE = "image"
    VIDEO = "video"


class LayerKey(str, Enum):
    L1_METADATA = "l1_metadata"
    L2_VISUAL = "l2_visual"
    L3_PHYSICS = "l3_physics"
    L4_PROVENANCE = "l4_provenance"
    L5_AUDIO = "l5_audio"
    L6_SCORING = "l6_scoring"


class LayerStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    WARNING = "warning"
    FAILED = "failed"
    UNSUPPORTED = "unsupported"
    NOT_APPLICABLE = "not_applicable"


class SessionStatus(str, Enum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    WARNING = "warning"
    FAILED = "failed"


class VerdictLabel(str, Enum):
    LIKELY_REAL = "likely_real"
    REAL_CAMERA_CAPTURE = "likely_real"
    LIKELY_AI = "likely_ai"
    AI_GENERATED = "likely_ai"
    MANIPULATED = "manipulated"
    REPLAYED_SCREEN = "replayed_screen"
    REPLAYED_FROM_SCREEN = "replayed_screen"
    SUSPICIOUS = "suspicious"
    INCONCLUSIVE = "inconclusive"

    @classmethod
    def _missing_(cls, value: object) -> VerdictLabel | None:
        if not isinstance(value, str):
            return None
        legacy = {
            "real_camera_capture": cls.LIKELY_REAL,
            "ai_generated": cls.LIKELY_AI,
            "replayed_from_screen": cls.REPLAYED_SCREEN,
        }
        return legacy.get(value)


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class EvidenceSignal(str, Enum):
    SUPPORTS_AUTHENTICITY = "supports_authenticity"
    SUPPORTS_SUSPICION = "supports_suspicion"
    NEUTRAL = "neutral"


class TimelineStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    WARNING = "warning"
    FAILED = "failed"


@dataclass(slots=True)
class CurrentUser:
    id: str
    email: str | None = None


@dataclass(slots=True)
class MediaAssetRecord:
    id: str
    user_id: str
    original_filename: str
    storage_bucket: str
    storage_path: str
    media_kind: MediaKind
    mime_type: str
    size_bytes: int
    sha256: str | None
    created_at: datetime
    updated_at: datetime
    preview_storage_path: str | None = None
    extension: str | None = None


@dataclass(slots=True)
class SessionRecord:
    id: str
    user_id: str
    media_asset_id: str
    status: SessionStatus
    verdict_label: VerdictLabel | None
    trust_score: int | None
    summary: str | None
    progress_percent: int
    started_at: datetime | None
    completed_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime
    model_version: str | None = None
    report_json: dict[str, Any] | None = None


@dataclass(slots=True)
class SessionAggregate:
    session: SessionRecord
    media_asset: MediaAssetRecord


@dataclass(slots=True)
class EvidenceRecord:
    id: str
    session_id: str
    layer_key: LayerKey
    title: str
    detail: str
    severity: Severity
    signal: EvidenceSignal
    metric_value: float | None
    created_at: datetime


@dataclass(slots=True)
class ContradictionRecord:
    id: str
    session_id: str
    title: str
    detail: str
    severity: Severity
    impacted_layers: list[LayerKey]
    created_at: datetime


@dataclass(slots=True)
class LayerResultRecord:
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


@dataclass(slots=True)
class TimelineRecord:
    id: str
    session_id: str
    stage: str
    status: TimelineStatus
    message: str
    progress_percent: int
    started_at: datetime | None
    completed_at: datetime | None


@dataclass(slots=True)
class LayerEvidence:
    title: str
    detail: str
    severity: Severity
    signal: EvidenceSignal
    metric_value: float | None = None


@dataclass(slots=True)
class LayerContradiction:
    title: str
    detail: str
    severity: Severity
    impacted_layers: list[LayerKey]


@dataclass(slots=True)
class LayerExecutionResult:
    layer_key: LayerKey
    status: LayerStatus
    summary: str
    score_signal: float
    confidence: float
    warnings: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)
    evidence_items: list[LayerEvidence] = field(default_factory=list)
    candidate_contradictions: list[LayerContradiction] = field(default_factory=list)


@dataclass(slots=True)
class ScoringResult:
    final_score: int
    verdict_label: VerdictLabel
    summary: str
    confidence: float
    contradiction_items: list[LayerContradiction]
    breakdown: dict[str, Any]


@dataclass(slots=True)
class ResultsBundle:
    session: SessionAggregate
    layer_results: list[LayerResultRecord]
    evidence_items: list[EvidenceRecord]
    contradiction_items: list[ContradictionRecord]
    timeline: list[TimelineRecord]


@dataclass(slots=True)
class FileValidationResult:
    media_kind: MediaKind
    mime_type: str
    extension: str
    size_bytes: int
    sha256: str
    warnings: list[str] = field(default_factory=list)
