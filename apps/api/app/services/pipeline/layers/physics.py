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
    evidence_items: list[LayerEvidence] = []

    if risk >= 0.68:
        evidence_items.append(
            LayerEvidence(
                title="Screen-recapture indicators elevated",
                detail=(
                    "Moire, periodic grid energy, or compression boundary signals suggest the media may have been "
                    f"replayed from a screen (risk {risk:.2f})."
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
                detail="The sampled frames did not show a strong periodic grid or moire signature.",
                severity=Severity.LOW,
                signal=EvidenceSignal.SUPPORTS_AUTHENTICITY,
                metric_value=risk,
            )
        )

    return LayerExecutionResult(
        layer_key=LayerKey.L3_PHYSICS,
        status=LayerStatus.COMPLETED,
        summary=(
            "Camera physics and screen reality layer inspected moire, pixel-grid periodicity, "
            f"compression fingerprints, and brightness pulse hooks. Screen replay risk is {risk:.2f}."
        ),
        score_signal=1.0 - risk,
        confidence=0.61 if int(metrics["frame_count"]) > 0 else 0.38,
        evidence_items=evidence_items,
        details={
            **metrics,
            "hooks": {
                "rolling_shutter_blur": {
                    "status": "placeholder",
                    "message": "Reserved for motion- and exposure-aware rolling shutter consistency checks.",
                },
                "reflection_pixel_grid": {
                    "status": "placeholder",
                    "message": "Reserved for reflection and subpixel grid verification.",
                },
            },
        },
    )
