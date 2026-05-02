from __future__ import annotations

from app.models.domain import (
    EvidenceSignal,
    LayerEvidence,
    LayerExecutionResult,
    LayerKey,
    LayerStatus,
    Severity,
)
from app.services.physics.heuristics import analyze_screen_reality
from app.services.pipeline.cache import (
    get_cached_layer_result,
    make_layer_cache_key,
    store_cached_layer_result,
)
from app.services.pipeline.media_cache import get_decoded_frames
from app.services.pipeline.types import PipelineContext


def run_physics_layer(context: PipelineContext) -> LayerExecutionResult:
    model_version = context.session.session.model_version or "unversioned"
    cache_key = make_layer_cache_key(
        layer_name=LayerKey.L3_PHYSICS.value,
        sha256=context.validation.sha256,
        model_version=model_version,
    )
    cached = get_cached_layer_result(cache_key)
    if cached is not None:
        context.shared["physics_metrics"] = cached.details
        return cached

    frames = get_decoded_frames(
        context.shared,
        media_path=context.local_media_path,
        media_kind=context.validation.media_kind,
    )
    metrics = analyze_screen_reality(
        context.local_media_path,
        context.validation.media_kind,
        frames=frames,
    )
    context.shared["physics_metrics"] = metrics

    risk = float(metrics["screen_replay_risk"])
    aligned_signal_count = int(metrics.get("aligned_signal_count", 0))
    metadata_details = context.shared.get("metadata_details") or {}
    natural_sensor_noise_score = float(metrics.get("natural_sensor_noise_score", 0.0) or 0.0)
    weak_sensor_noise_score = float(metrics.get("weak_sensor_noise_score", 0.0) or 0.0)
    compression_pattern_score = float(metrics.get("camera_compression_fingerprint_score", 0.0))
    jpeg_quantization_score = float(metrics.get("jpeg_quantization_score", 0.0))
    demosaicing_hint_score = float(metrics.get("demosaicing_hint_score", 0.0))
    direct_camera_origin_proof_score = float(metrics.get("direct_camera_origin_proof_score", 0.0))
    frame_count = int(metrics.get("frame_count", 0))
    evidence_items: list[LayerEvidence] = []
    warnings: list[str] = []

    if risk >= 0.72:
        evidence_items.append(
            LayerEvidence(
                title="Aligned screen-recapture indicators detected",
                detail=(
                    "Multiple display-style cues aligned, including periodic grid energy, moire, or subpixel chroma structure, "
                    f"suggesting the media may have been replayed from a screen (risk {risk:.2f})."
                ),
                severity=Severity.HIGH,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
                metric_value=risk,
            )
        )
    elif direct_camera_origin_proof_score >= 0.72:
        evidence_items.append(
            LayerEvidence(
                title="Direct camera-origin physics cues aligned",
                detail=(
                    "Sensor-noise, JPEG/camera compression, and demosaicing-style cues aligned strongly enough "
                    f"to support camera origin (proof {direct_camera_origin_proof_score:.2f})."
                ),
                severity=Severity.LOW,
                signal=EvidenceSignal.SUPPORTS_AUTHENTICITY,
                metric_value=direct_camera_origin_proof_score,
            )
        )
    elif risk <= 0.3:
        evidence_items.append(
            LayerEvidence(
                title="Low screen-replay evidence is neutral",
                detail="The replay checks did not find strong screen cues, but that alone is not proof of camera origin.",
                severity=Severity.LOW,
                signal=EvidenceSignal.NEUTRAL,
                metric_value=risk,
            )
        )

    if aligned_signal_count == 1 and risk >= 0.42:
        evidence_items.append(
            LayerEvidence(
                title="Single replay-style cue detected",
                detail=(
                    "One screen-style clue was elevated, but the rest of the replay evidence was not aligned strongly enough "
                    "to treat it as decisive on its own."
                ),
                severity=Severity.LOW,
                signal=EvidenceSignal.NEUTRAL,
                metric_value=risk,
            )
        )

    if frame_count == 0:
        warnings.append("Camera physics analysis could not decode usable frames.")
    if context.validation.extension in {"heic", "heif"} and frame_count == 0:
        warnings.append("HEIC/HEIF camera-physics decoding is unavailable in the current environment.")
    if direct_camera_origin_proof_score < 0.45 and risk <= 0.3:
        evidence_items.append(
            LayerEvidence(
                title="Physics remained neutral on origin",
                detail="Low replay risk was not strong enough to prove direct camera origin.",
                severity=Severity.LOW,
                signal=EvidenceSignal.NEUTRAL,
                metric_value=direct_camera_origin_proof_score,
            )
        )
    if metadata_details.get("exif_present") and direct_camera_origin_proof_score < 0.4:
        evidence_items.append(
            LayerEvidence(
                title="Metadata exceeded physics proof",
                detail="Camera metadata was present, but direct physics origin proof stayed weak.",
                severity=Severity.LOW,
                signal=EvidenceSignal.NEUTRAL,
                metric_value=direct_camera_origin_proof_score,
            )
        )

    result = LayerExecutionResult(
        layer_key=LayerKey.L3_PHYSICS,
        status=LayerStatus.WARNING if warnings else LayerStatus.COMPLETED,
        summary=(
            "Camera physics inspected sensor-noise realism, JPEG/camera fingerprint hints, demosaicing-like color structure, "
            f"and replay cues. Direct camera-origin proof is {direct_camera_origin_proof_score:.2f}; screen replay risk is {risk:.2f}."
        ),
        score_signal=max(0.08, min(0.96, 0.46 + (direct_camera_origin_proof_score * 0.4) - (risk * 0.26))),
        confidence=0.71 if frame_count > 0 else 0.2,
        warnings=warnings,
        evidence_items=evidence_items,
        details={
            **metrics,
            "natural_sensor_noise_score": round(natural_sensor_noise_score, 4),
            "weak_sensor_noise_score": round(weak_sensor_noise_score, 4),
            "weak_sensor_origin": weak_sensor_noise_score >= 0.55 and direct_camera_origin_proof_score < 0.45,
            "camera_compression_fingerprint_score": round(compression_pattern_score, 4),
            "jpeg_quantization_hint": round(jpeg_quantization_score, 4),
            "jpeg_quantization_score": round(jpeg_quantization_score, 4),
            "compression_pattern_score": round(compression_pattern_score, 4),
            "demosaicing_hint_score": round(demosaicing_hint_score, 4),
            "screen_grid_score": metrics.get("grid_periodicity_score"),
            "periodicity_score": metrics.get("grid_periodicity_score"),
            "refresh_banding_score": metrics.get("refresh_band_score"),
            "screen_replay_risk": round(risk, 4),
            "glare_recapture_score": round(
                max(float(metrics.get("moire_score", 0.0)), float(metrics.get("refresh_band_score", 0.0)))
                * 0.6,
                4,
            ),
            "direct_camera_origin_proof_score": round(direct_camera_origin_proof_score, 4),
        },
    )
    context.shared["physics_metrics"] = result.details
    store_cached_layer_result(cache_key, result)
    return result
