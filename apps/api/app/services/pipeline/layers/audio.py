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
from app.services.pipeline.types import PipelineContext


def run_audio_layer(context: PipelineContext) -> LayerExecutionResult:
    if context.validation.media_kind.value == "image":
        return LayerExecutionResult(
            layer_key=LayerKey.L5_AUDIO,
            status=LayerStatus.NOT_APPLICABLE,
            summary="Audio analysis is not applicable to still images.",
            score_signal=0.5,
            confidence=0.0,
            details={"status": "not_applicable"},
        )

    analysis = analyze_audio_continuity(context.local_media_path, context.workdir)
    status_value = analysis.get("status", "completed")
    continuity_risk = float(analysis.get("continuity_risk", 0.5))
    warnings = [analysis["warning"]] if analysis.get("warning") else []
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

    return LayerExecutionResult(
        layer_key=LayerKey.L5_AUDIO,
        status=layer_status,
        summary=analysis["summary"],
        score_signal=1.0 - continuity_risk if layer_status == LayerStatus.COMPLETED else 0.5,
        confidence=0.55 if layer_status == LayerStatus.COMPLETED else 0.2,
        warnings=warnings,
        evidence_items=evidence_items,
        details={
            **analysis,
            "hooks": {
                "synthetic_voice": {
                    "status": "placeholder",
                    "message": "Reserved for synthetic voice classifier integration.",
                },
                "lip_sync": {
                    "status": "placeholder",
                    "message": "Reserved for audiovisual alignment checks.",
                },
            },
        },
    )
