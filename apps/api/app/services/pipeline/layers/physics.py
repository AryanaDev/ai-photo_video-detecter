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
from app.services.pipeline.types import PipelineContext


def run_physics_layer(context: PipelineContext) -> LayerExecutionResult:
    metrics = analyze_screen_reality(context.local_media_path, context.validation.media_kind)
    context.shared["physics_metrics"] = metrics

    risk = float(metrics["screen_recapture_risk"])
    aligned_signal_count = int(metrics.get("aligned_signal_count", 0))
    visual_metrics = context.shared.get("visual_metrics") or {}
    residual_noise_std = float(visual_metrics.get("residual_noise_std", 0.0) or 0.0)
    natural_sensor_noise_score = max(0.0, min(1.0, residual_noise_std / 0.02))
    weak_sensor_noise_score = max(0.0, min(1.0, (0.015 - residual_noise_std) / 0.015))
    compression_pattern_score = float(metrics.get("compression_fingerprint_score", 0.0))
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
    elif risk <= 0.3:
        evidence_items.append(
            LayerEvidence(
                title="Physics layer found weak screen-grid evidence",
                detail="The sampled frames did not show aligned periodic grid, moire, or display-subpixel signatures.",
                severity=Severity.LOW,
                signal=EvidenceSignal.SUPPORTS_AUTHENTICITY,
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

    return LayerExecutionResult(
        layer_key=LayerKey.L3_PHYSICS,
        status=LayerStatus.WARNING if warnings else LayerStatus.COMPLETED,
        summary=(
            "Camera physics and replay layer inspected grid periodicity, moire interference, "
            f"subpixel chroma structure, refresh-band motion, and weak compression fingerprints. Screen replay risk is {risk:.2f}."
        ),
        score_signal=1.0 - risk,
        confidence=0.71 if frame_count > 0 else 0.2,
        warnings=warnings,
        evidence_items=evidence_items,
        details={
            **metrics,
            "natural_sensor_noise_score": round(natural_sensor_noise_score, 4),
            "weak_sensor_noise_score": round(weak_sensor_noise_score, 4),
            "jpeg_quantization_hint": round(compression_pattern_score, 4),
            "compression_pattern_score": round(compression_pattern_score, 4),
            "demosaicing_hint_score": round(natural_sensor_noise_score * 0.7, 4),
            "screen_grid_score": metrics.get("grid_periodicity_score"),
            "periodicity_score": metrics.get("grid_periodicity_score"),
            "refresh_banding_score": metrics.get("refresh_band_score"),
            "glare_recapture_score": round(
                max(float(metrics.get("moire_score", 0.0)), float(metrics.get("refresh_band_score", 0.0)))
                * 0.6,
                4,
            ),
        },
    )
