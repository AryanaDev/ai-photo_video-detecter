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
from app.services.pipeline.types import PipelineContext
from app.services.provenance.c2pa import inspect_c2pa


def run_provenance_layer(context: PipelineContext) -> LayerExecutionResult:
    model_version = context.session.session.model_version or "unversioned"
    cache_key = make_layer_cache_key(
        layer_name=LayerKey.L4_PROVENANCE.value,
        sha256=context.validation.sha256,
        model_version=model_version,
    )
    cached = get_cached_layer_result(cache_key)
    if cached is not None:
        context.shared["provenance_details"] = cached.details
        return cached

    result = inspect_c2pa(context.local_media_path)
    manifest_status = str(result.get("manifest_status", "warning"))
    metadata_probe = context.shared.get("metadata_probe") or {}
    metadata_details = metadata_probe.get("exif") or {}
    metadata_text = " ".join(str(value) for value in metadata_details.values()).lower()
    software_tag = str((context.shared.get("metadata_details") or {}).get("software_tag") or "").lower()
    generator_tags = list((context.shared.get("metadata_details") or {}).get("generator_tags") or [])
    combined_text = f"{metadata_text}\n{software_tag}\n{' '.join(generator_tags).lower()}"

    evidence_items: list[LayerEvidence] = []
    layer_status = LayerStatus.COMPLETED
    score_signal = 0.5
    confidence = 0.3
    warnings: list[str] = []
    declared_ai_generation = "ai" in combined_text and any(
        token in combined_text for token in ("generated", "synthetic", "stable diffusion", "midjourney")
    ) or bool(generator_tags)
    declared_camera_origin = bool(metadata_details.get("Make") or metadata_details.get("Model"))
    trusted_editor_chain = [tag for tag in ("Photoshop", "Lightroom", "CapCut", "Premiere", "Final Cut", "Canva") if tag.lower() in combined_text]
    watermark_hints = [
        hint
        for hint in ("c2pa", "content credentials", "watermark", "synthid", "invisible watermark")
        if hint in combined_text
    ]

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
    elif manifest_status == "present_unverified":
        score_signal = 0.62
        confidence = 0.5
        evidence_items.append(
            LayerEvidence(
                title="Embedded provenance markers detected",
                detail="C2PA/JUMBF-style markers were found in the file, but local verification could not fully validate them.",
                severity=Severity.MEDIUM,
                signal=EvidenceSignal.NEUTRAL,
            )
        )
    elif manifest_status == "not_present":
        score_signal = 0.5
        confidence = 0.35
        evidence_items.append(
            LayerEvidence(
                title="No signed provenance manifest found",
                detail="The file did not contain detectable C2PA/JUMBF provenance markers.",
                severity=Severity.LOW,
                signal=EvidenceSignal.NEUTRAL,
            )
        )
    else:
        layer_status = LayerStatus.WARNING
        warnings.append(result["summary"])
        if result.get("tooling_status") == "cli_unparseable":
            warnings.append("Installed C2PA tooling returned an unparseable result.")
    if result.get("tooling_status") == "marker_scan_only":
        warnings.append("C2PA verification tooling is unavailable; only marker scanning was possible.")

    provenance_result = LayerExecutionResult(
        layer_key=LayerKey.L4_PROVENANCE,
        status=layer_status,
        summary=result["summary"],
        score_signal=score_signal,
        confidence=confidence,
        warnings=warnings,
        evidence_items=evidence_items,
        details={
            **result,
            "c2pa_presence": manifest_status in {"verified", "present_unverified"},
            "declared_ai_generation": declared_ai_generation,
            "declared_camera_origin": declared_camera_origin,
            "trusted_editor_chain": trusted_editor_chain,
            "signed_export_chain": trusted_editor_chain if manifest_status == "verified" else [],
            "watermark_hints": watermark_hints,
            "watermark_hooks_available": bool(watermark_hints),
        },
    )
    context.shared["provenance_details"] = provenance_result.details
    store_cached_layer_result(cache_key, provenance_result)
    return provenance_result
