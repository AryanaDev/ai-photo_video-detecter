from __future__ import annotations

from app.models.domain import (
    EvidenceSignal,
    LayerEvidence,
    LayerExecutionResult,
    LayerKey,
    LayerStatus,
    Severity,
)
from app.services.pipeline.cache import (
    get_cached_layer_result,
    make_layer_cache_key,
    store_cached_layer_result,
)
from app.services.pipeline.media_cache import get_decoded_frames
from app.services.pipeline.types import PipelineContext
from app.services.visual.heuristics import analyze_visual_artifacts


def run_visual_layer(context: PipelineContext) -> LayerExecutionResult:
    model_version = context.session.session.model_version or "unversioned"
    cache_key = make_layer_cache_key(
        layer_name=LayerKey.L2_VISUAL.value,
        sha256=context.validation.sha256,
        model_version=model_version,
    )
    cached = get_cached_layer_result(cache_key)
    if cached is not None:
        context.shared["visual_metrics"] = cached.details
        return cached

    metadata_details = context.shared.get("metadata_details") or {}
    provenance_details = context.shared.get("provenance_details") or {}
    force_expensive = bool(
        metadata_details.get("generator_tags")
        or metadata_details.get("editor_tags")
        or metadata_details.get("social_recompression_tags")
        or provenance_details.get("declared_ai_generation")
        or provenance_details.get("trusted_editor_chain")
    )
    frames = get_decoded_frames(
        context.shared,
        media_path=context.local_media_path,
        media_kind=context.validation.media_kind,
    )
    metrics = analyze_visual_artifacts(
        context.local_media_path,
        context.validation.media_kind,
        workdir=context.workdir,
        frames=frames,
        force_expensive=force_expensive,
    )
    context.shared["visual_metrics"] = metrics

    ai_risk = float(metrics.get("visual_ai_artifact_risk", metrics["ai_artifact_risk"]))
    manipulation_risk = float(metrics.get("manipulation_visual_risk", 0.5))
    text_risk = float(metrics.get("text_distortion_risk", 0.0))
    frame_count = int(metrics.get("frame_count", 0))
    model_agreement = float(metrics.get("model_agreement", 0.0))
    computed_signals = list(metrics.get("computed_signals", []))
    warnings: list[str] = []
    evidence_items: list[LayerEvidence] = []

    if ai_risk >= 0.7:
        evidence_items.append(
            LayerEvidence(
                title="Visual AI-artifact risk elevated",
                detail=(
                    "Oversmoothing, repeated texture, residual-noise, or detail-consistency heuristics were elevated "
                    f"(AI artifact risk {ai_risk:.2f})."
                ),
                severity=Severity.HIGH,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
                metric_value=ai_risk,
            )
        )
    elif ai_risk >= 0.5:
        evidence_items.append(
            LayerEvidence(
                title="Multiple heuristic AI signals aligned",
                detail=(
                    "The visual heuristic ensemble found several AI-like cues across texture, frequency, "
                    f"or noise analysis (risk {ai_risk:.2f}, agreement {model_agreement:.2f})."
                ),
                severity=Severity.MEDIUM,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
                metric_value=ai_risk,
            )
        )
    elif ai_risk <= 0.28:
        evidence_items.append(
            LayerEvidence(
                title="Visual texture looks comparatively natural",
                detail="The sampled frames retained comparatively natural detail, residual noise, and lower repeat-pattern scores.",
                severity=Severity.LOW,
                signal=EvidenceSignal.SUPPORTS_AUTHENTICITY,
                metric_value=ai_risk,
            )
        )

    if manipulation_risk >= 0.6:
        evidence_items.append(
            LayerEvidence(
                title="Local visual inconsistency suggests editing",
                detail=(
                    "Clone-like self-similarity, detail spread, or residual-noise inconsistency suggests "
                    f"possible compositing or post-processing (risk {manipulation_risk:.2f})."
                ),
                severity=Severity.MEDIUM,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
                metric_value=manipulation_risk,
            )
        )

    if computed_signals:
        evidence_items.append(
            LayerEvidence(
                title="Visual signals actually computed",
                detail=f"Signals computed: {', '.join(computed_signals[:8])}.",
                severity=Severity.LOW,
                signal=EvidenceSignal.NEUTRAL,
                metric_value=model_agreement,
            )
        )

    if text_risk >= 0.55:
        evidence_items.append(
            LayerEvidence(
                title="Text-like regions looked difficult to read",
                detail=(
                    "OCR-aware checks found text-shaped regions whose legibility was weaker than expected, "
                    f"which can align with synthetic or edited imagery (risk {text_risk:.2f})."
                ),
                severity=Severity.MEDIUM,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
                metric_value=text_risk,
            )
        )

    if frame_count == 0:
        warnings.append("Visual artifact analysis could not decode usable frames.")
    if context.validation.extension in {"heic", "heif"} and frame_count == 0:
        warnings.append("HEIC/HEIF visual decoding is unavailable in the current environment.")

    summary = (
        "Visual layer ran a cheap-first heuristic ensemble over diffusion-like texture, oversmoothing, "
        "microtexture weakness, repetition, text distortion, and temporal consistency. "
        f"Aggregate AI artifact risk is {ai_risk:.2f}; manipulation-oriented visual risk is {manipulation_risk:.2f}."
    )

    result = LayerExecutionResult(
        layer_key=LayerKey.L2_VISUAL,
        status=LayerStatus.WARNING if warnings else LayerStatus.COMPLETED,
        summary=summary,
        score_signal=max(0.04, 1.0 - ((ai_risk * 0.7) + (manipulation_risk * 0.3))),
        confidence=min(0.9, 0.28 + (0.18 if frame_count > 0 else 0.0) + (model_agreement * 0.38)),
        warnings=warnings,
        evidence_items=evidence_items,
        details={
            **metrics,
            "high_frequency_weakness_score": metrics.get("oversmoothing_score"),
            "repeated_texture_score": metrics.get("texture_repeat_score"),
            "edge_blending_anomaly_score": metrics.get("detail_inconsistency_score"),
            "text_logo_distortion_hint": metrics.get("text_distortion_risk"),
            "diffusion_like_texture_score": metrics.get("texture_repeat_score"),
            "unnatural_lighting_hint": metrics.get("banding_score"),
            "noise_synthetic_score": metrics.get("noise_synthetic_score"),
            "visual_ai_artifact_risk": metrics.get("visual_ai_artifact_risk", metrics.get("ai_artifact_risk")),
            "synthetic_artifact_score": metrics.get("visual_ai_artifact_risk", metrics.get("ai_artifact_risk")),
            "model_agreement": metrics.get("model_agreement"),
            "global_ai_score": metrics.get("global_ai_score"),
            "patch_ai_score": metrics.get("patch_ai_score"),
            "frequency_ai_score": metrics.get("frequency_ai_score"),
            "computed_signals": computed_signals,
            "face_skin_smoothness_score": metrics.get("face_skin_smoothness_score"),
            "face_geometry_hook": metrics.get("face_geometry_hook", "unavailable"),
            "face_hand_geometry_hook": metrics.get("hand_geometry_hook", "unavailable"),
        },
    )
    context.shared["visual_metrics"] = result.details
    store_cached_layer_result(cache_key, result)
    return result
