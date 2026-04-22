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
    metrics = analyze_visual_artifacts(context.local_media_path, context.validation.media_kind)
    context.shared["visual_metrics"] = metrics

    ai_risk = float(metrics["ai_artifact_risk"])
    evidence_items: list[LayerEvidence] = []

    if ai_risk >= 0.65:
        evidence_items.append(
            LayerEvidence(
                title="Visual artifact risk elevated",
                detail=(
                    "Repeated texture, smoothing, or edge inconsistency heuristics were elevated "
                    f"(AI artifact risk {ai_risk:.2f})."
                ),
                severity=Severity.HIGH,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
                metric_value=ai_risk,
            )
        )
    elif ai_risk <= 0.3:
        evidence_items.append(
            LayerEvidence(
                title="Visual texture looks comparatively natural",
                detail="The sampled frames retained more natural high-frequency detail and lower repeat-pattern scores.",
                severity=Severity.LOW,
                signal=EvidenceSignal.SUPPORTS_AUTHENTICITY,
                metric_value=ai_risk,
            )
        )

    summary = (
        "Visual heuristic layer measured oversmoothing, repeated texture, edge inconsistency, "
        f"and lightweight flicker hooks. Aggregate AI artifact risk is {ai_risk:.2f}."
    )

    return LayerExecutionResult(
        layer_key=LayerKey.L2_VISUAL,
        status=LayerStatus.COMPLETED,
        summary=summary,
        score_signal=1.0 - ai_risk,
        confidence=0.58 if int(metrics["frame_count"]) > 0 else 0.35,
        evidence_items=evidence_items,
        details={
            **metrics,
            "hooks": {
                "text_distortion": {
                    "status": "placeholder",
                    "message": "Interface reserved for OCR-aware glyph distortion analysis.",
                },
                "hand_face_anomaly": {
                    "status": "placeholder",
                    "message": "Interface reserved for anatomical anomaly inference.",
                },
            },
        },
    )
