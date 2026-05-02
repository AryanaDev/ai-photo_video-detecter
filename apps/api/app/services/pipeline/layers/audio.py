from __future__ import annotations

from app.models.domain import (
    EvidenceSignal,
    LayerEvidence,
    LayerExecutionResult,
    LayerKey,
    LayerStatus,
    Severity,
)
from app.services.audio.analysis import analyze_audio_continuity
from app.services.pipeline.cache import (
    get_cached_layer_result,
    make_layer_cache_key,
    store_cached_layer_result,
)
from app.services.pipeline.types import PipelineContext


def run_audio_layer(context: PipelineContext) -> LayerExecutionResult:
    if context.validation.media_kind.value == "image":
        warning = "Audio/timeline analysis not applicable to images"
        return LayerExecutionResult(
            layer_key=LayerKey.L5_AUDIO,
            status=LayerStatus.NOT_APPLICABLE,
            summary=warning,
            score_signal=0.5,
            confidence=0.0,
            warnings=[warning],
            details={"status": "not_applicable", "warning": warning},
        )

    model_version = context.session.session.model_version or "unversioned"
    cache_key = make_layer_cache_key(
        layer_name=LayerKey.L5_AUDIO.value,
        sha256=context.validation.sha256,
        model_version=model_version,
    )
    cached = get_cached_layer_result(cache_key)
    if cached is not None:
        return cached

    analysis = analyze_audio_continuity(context.local_media_path, context.workdir)
    status_value = analysis.get("status", "completed")
    continuity_risk = float(analysis.get("continuity_risk", 0.5))
    warnings = [analysis["warning"]] if analysis.get("warning") else []
    metadata = context.shared.get("metadata_probe") or {}
    visual_metrics = context.shared.get("visual_metrics") or {}
    duration_seconds = analysis.get("duration_seconds") or metadata.get("duration_seconds")
    frame_rate = metadata.get("frame_rate") or metadata.get("fps")
    audio_presence = bool(metadata.get("has_audio", status_value != "not_applicable"))
    temporal_flicker_hint = float(visual_metrics.get("temporal_inconsistency_score", 0.0) or 0.0)
    motion_inconsistency_hint = temporal_flicker_hint
    sampled_frame_count = int(visual_metrics.get("frame_count", 0) or 0)
    frame_rate_container_mismatch = bool(
        metadata.get("frame_rate")
        and frame_rate
        and abs(float(metadata.get("frame_rate")) - float(frame_rate)) > 0.5
    )
    evidence_items: list[LayerEvidence] = []

    if continuity_risk >= 0.65:
        evidence_items.append(
            LayerEvidence(
                title="Audio continuity anomalies elevated",
                detail=(
                    "Silence segmentation, MFCC delta spikes, or room-tone shifts suggest "
                    f"possible splicing (risk {continuity_risk:.2f})."
                ),
                severity=Severity.MEDIUM,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
                metric_value=continuity_risk,
            )
        )
    elif 0.0 <= continuity_risk <= 0.3 and status_value == "completed":
        evidence_items.append(
            LayerEvidence(
                title="Audio continuity looked comparatively stable",
                detail="The extracted audio did not show strong silence or splice heuristics.",
                severity=Severity.LOW,
                signal=EvidenceSignal.SUPPORTS_AUTHENTICITY,
                metric_value=continuity_risk,
            )
        )

    if status_value == "not_applicable":
        layer_status = LayerStatus.NOT_APPLICABLE
    elif status_value == "unsupported":
        layer_status = LayerStatus.UNSUPPORTED
    elif status_value == "warning":
        layer_status = LayerStatus.WARNING
    else:
        layer_status = LayerStatus.COMPLETED

    result = LayerExecutionResult(
        layer_key=LayerKey.L5_AUDIO,
        status=layer_status,
        summary=analysis["summary"],
        score_signal=1.0 - continuity_risk if layer_status == LayerStatus.COMPLETED else 0.5,
        confidence=0.55 if layer_status == LayerStatus.COMPLETED else 0.2,
        warnings=warnings,
        evidence_items=evidence_items,
        details={
            **analysis,
            "frame_rate": frame_rate,
            "duration_seconds": duration_seconds,
            "audio_presence": audio_presence,
            "sampled_frame_count": sampled_frame_count,
            "frame_sampling_strategy": "sampled_frames_progressive",
            "temporal_flicker_hint": round(temporal_flicker_hint, 4),
            "motion_inconsistency_hint": round(motion_inconsistency_hint, 4),
            "identity_drift_hint": "unavailable",
            "splice_point_hint": round(float(analysis.get("splice_risk", continuity_risk)), 4),
            "room_tone_continuity_hint": round(1.0 - float(analysis.get("room_tone_score", 0.0)), 4)
            if status_value == "completed"
            else None,
            "lip_sync_hint": "unavailable",
            "frame_rate_container_mismatch": frame_rate_container_mismatch,
        },
    )
    store_cached_layer_result(cache_key, result)
    return result
