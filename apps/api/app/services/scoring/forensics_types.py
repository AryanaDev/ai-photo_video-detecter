from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.models.domain import MediaKind


class ProductVerdict(str, Enum):
    LIKELY_REAL = "likely_real"
    LIKELY_AI = "likely_ai"
    MANIPULATED = "manipulated"
    SCREEN_REPLAY = "screen_replay"
    SUSPICIOUS = "suspicious"
    INCONCLUSIVE = "inconclusive"


class InternalVerdict(str, Enum):
    LIKELY_CAMERA_CAPTURED = "likely_camera_captured"
    LIKELY_AI_GENERATED = "likely_ai_generated"
    LIKELY_MANIPULATED = "likely_manipulated"
    LIKELY_SCREEN_RECAPTURE = "likely_screen_recapture"
    INCONCLUSIVE = "inconclusive"


class ConfidenceLabel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class BinaryDecision(str, Enum):
    AI = "ai"
    REAL = "real"
    UNCERTAIN = "uncertain"


@dataclass(slots=True)
class BinaryDecisionResult:
    binary_decision: BinaryDecision
    binary_confidence: int
    binary_reason: str


@dataclass(slots=True)
class AILikelihoodResult:
    ai_likelihood_score: int
    human_score: int
    result_label: str
    ai_likelihood_label: str
    ai_likelihood_reason: str


@dataclass(slots=True)
class MetadataLayerResult:
    available: bool
    status: str
    warnings: list[str] = field(default_factory=list)
    exif_present: bool | None = None
    camera_make: str | None = None
    camera_model: str | None = None
    lens_info: str | None = None
    timestamp: str | None = None
    gps_present: bool | None = None
    orientation: str | None = None
    software_tag: str | None = None
    edit_history_tags: list[str] = field(default_factory=list)
    xmp_present: bool | None = None
    png_text_chunks: list[str] = field(default_factory=list)
    heic_metadata_present: bool | None = None
    c2pa_hint_present: bool | None = None
    video_container: str | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    frame_rate: float | None = None
    bitrate_kbps: float | None = None
    encoder: str | None = None
    audio_sample_rate: int | None = None
    audio_channels: int | None = None
    generator_tags: list[str] = field(default_factory=list)
    editor_tags: list[str] = field(default_factory=list)
    social_recompression_tags: list[str] = field(default_factory=list)
    metadata_authenticity_score: float = 0.0
    metadata_manipulation_risk: float = 0.0
    stripped_metadata_risk: float = 0.0


@dataclass(slots=True)
class VisualArtifactsLayerResult:
    available: bool
    status: str
    warnings: list[str] = field(default_factory=list)
    oversmoothing_score: float = 0.0
    high_frequency_weakness_score: float = 0.0
    repeated_texture_score: float = 0.0
    edge_blending_anomaly_score: float = 0.0
    text_logo_distortion_hint: float = 0.0
    face_hand_geometry_hook: str = "unavailable"
    diffusion_like_texture_score: float = 0.0
    unnatural_lighting_hint: float = 0.0
    synthetic_artifact_score: float = 0.0
    visual_ai_artifact_risk: float = 0.0
    global_ai_score: float = 0.0
    patch_ai_score: float = 0.0
    frequency_ai_score: float = 0.0
    noise_synthetic_score: float = 0.0
    model_agreement: float = 0.0
    manipulation_visual_risk: float = 0.0
    temporal_inconsistency_score: float = 0.0
    computed_signals: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CameraPhysicsLayerResult:
    available: bool
    status: str
    warnings: list[str] = field(default_factory=list)
    natural_sensor_noise_score: float = 0.0
    weak_sensor_noise_score: float = 0.0
    jpeg_quantization_hint: float = 0.0
    jpeg_quantization_score: float = 0.0
    camera_compression_fingerprint_score: float = 0.0
    compression_pattern_score: float = 0.0
    demosaicing_hint_score: float = 0.0
    direct_camera_origin_proof_score: float = 0.0
    weak_sensor_origin: bool = False
    screen_grid_score: float = 0.0
    moire_score: float = 0.0
    periodicity_score: float = 0.0
    refresh_banding_score: float = 0.0
    glare_recapture_score: float = 0.0
    screen_recapture_score: float = 0.0
    screen_replay_risk: float = 0.0


@dataclass(slots=True)
class ProvenanceLayerResult:
    available: bool
    status: str
    warnings: list[str] = field(default_factory=list)
    c2pa_presence: bool = False
    c2pa_verified: bool = False
    declared_ai_generation: bool = False
    declared_camera_origin: bool = False
    trusted_editor_chain: list[str] = field(default_factory=list)
    signed_export_chain: list[str] = field(default_factory=list)
    watermark_hints: list[str] = field(default_factory=list)
    manifest_status: str | None = None


@dataclass(slots=True)
class AudioTimelineLayerResult:
    available: bool
    status: str
    warnings: list[str] = field(default_factory=list)
    frame_rate: float | None = None
    duration_seconds: float | None = None
    audio_presence: bool | None = None
    temporal_flicker_hint: float = 0.0
    motion_inconsistency_hint: float = 0.0
    identity_drift_hint: str = "unavailable"
    splice_point_hint: float = 0.0
    room_tone_continuity_hint: float | None = None
    lip_sync_hint: str = "unavailable"
    continuity_risk: float = 0.0


@dataclass(slots=True)
class LayerResults:
    metadata: MetadataLayerResult
    visual_artifacts: VisualArtifactsLayerResult
    camera_physics: CameraPhysicsLayerResult
    provenance: ProvenanceLayerResult
    audio_timeline: AudioTimelineLayerResult


@dataclass(slots=True)
class ForensicHintBundle:
    generator_tags: list[str] = field(default_factory=list)
    editor_tags: list[str] = field(default_factory=list)
    social_recompression_tags: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ForensicAnalysisContext:
    media_kind: MediaKind
    hints: ForensicHintBundle = field(default_factory=ForensicHintBundle)
    tool_warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class StructuredForensicResult:
    camera_origin_probability: float
    synthetic_ai_probability: float
    manipulation_probability: float
    screen_recapture_probability: float
    provenance_confidence: float
    ai_likelihood_score: int
    human_score: int
    result_label: str
    ai_likelihood_label: str
    ai_likelihood_reason: str
    final_trust_score: int
    verdict: ProductVerdict
    internal_verdict: InternalVerdict
    confidence: float
    confidence_label: ConfidenceLabel
    binary_decision: BinaryDecision
    binary_confidence: int
    binary_reason: str
    top_reasons: list[str]
    warnings: list[str]
    contradictions: list[str]
    layer_results: dict[str, Any]


def create_empty_layer_results() -> LayerResults:
    return LayerResults(
        metadata=MetadataLayerResult(available=False, status="missing"),
        visual_artifacts=VisualArtifactsLayerResult(available=False, status="missing"),
        camera_physics=CameraPhysicsLayerResult(available=False, status="missing"),
        provenance=ProvenanceLayerResult(available=False, status="missing"),
        audio_timeline=AudioTimelineLayerResult(available=False, status="missing"),
    )
