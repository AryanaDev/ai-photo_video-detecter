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
from app.services.provenance.c2pa import inspect_c2pa


def run_provenance_layer(context: PipelineContext) -> LayerExecutionResult:
    result = inspect_c2pa(context.local_media_path)
    manifest_status = result.get("manifest_status", "unsupported")

    evidence_items: list[LayerEvidence] = []
    layer_status = LayerStatus.COMPLETED
    score_signal = 0.5
    confidence = 0.25

    if manifest_status == "verified":
        score_signal = 0.95
        confidence = 0.92
        evidence_items.append(
            LayerEvidence(
                title="Signed provenance manifest verified",
                detail="A C2PA-compatible manifest was detected and parsed successfully.",
                severity=Severity.LOW,
                signal=EvidenceSignal.SUPPORTS_AUTHENTICITY,
            )
        )
    elif manifest_status == "not_present":
        score_signal = 0.55
        confidence = 0.35
    elif result.get("status") == "unsupported":
        layer_status = LayerStatus.UNSUPPORTED
        confidence = 0.2
    else:
        layer_status = LayerStatus.WARNING

    return LayerExecutionResult(
        layer_key=LayerKey.L4_PROVENANCE,
        status=layer_status,
        summary=result["summary"],
        score_signal=score_signal,
        confidence=confidence,
        evidence_items=evidence_items,
        details=result,
    )
