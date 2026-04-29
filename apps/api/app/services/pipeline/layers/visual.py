from __future__ import annotations

from app.models.domain import (
    EvidenceSignal,
    LayerEvidence,
    LayerExecutionResult,
    LayerKey,
    LayerStatus,
    Severity,
)
from app.services.pipeline.types import PipelineContext
from app.services.visual.heuristics import analyze_visual_artifacts


def run_visual_layer(context: PipelineContext) -> LayerExecutionResult:
    metrics = analyze_visual_artifacts(
        context.local_media_path,
        context.validation.media_kind,
        workdir=context.workdir,
    )
    context.shared["visual_metrics"] = metrics

    ai_risk = float(metrics["ai_artifact_risk"])
    manipulation_risk = float(metrics.get("manipulation_visual_risk", 0.5))
    text_risk = float(metrics.get("text_distortion_risk", 0.0))
    frame_count = int(metrics.get("frame_count", 0))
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
        "Visual layer measured oversmoothing, repeated texture, clone-like self-similarity, "
        "noise realism, OCR text legibility, and temporal consistency. "
        f"Aggregate AI artifact risk is {ai_risk:.2f}; manipulation-oriented visual risk is {manipulation_risk:.2f}."
    )

    return LayerExecutionResult(
        layer_key=LayerKey.L2_VISUAL,
        status=LayerStatus.WARNING if warnings else LayerStatus.COMPLETED,
        summary=summary,
        score_signal=max(0.04, 1.0 - ((ai_risk * 0.7) + (manipulation_risk * 0.3))),
        confidence=0.72 if frame_count > 0 else 0.2,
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
            "synthetic_artifact_score": metrics.get("ai_artifact_risk"),
            "face_hand_geometry_hook": "unavailable",
        },
    )
