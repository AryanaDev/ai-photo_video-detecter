from __future__ import annotations

from app.models.domain import (
    EvidenceSignal,
    LayerEvidence,
    LayerExecutionResult,
    LayerKey,
    LayerStatus,
    Severity,
)
from app.services.media.probe import probe_media
from app.services.pipeline.types import PipelineContext

GENERATIVE_SOFTWARE_KEYWORDS = (
    "midjourney",
    "stable diffusion",
    "dall-e",
    "firefly",
    "comfyui",
    "automatic1111",
    "imagen",
)
EDITOR_SOFTWARE_KEYWORDS = (
    "photoshop",
    "lightroom",
    "capcut",
    "premiere",
    "davinci",
    "gimp",
    "canva",
)


def run_metadata_layer(context: PipelineContext) -> LayerExecutionResult:
    metadata = probe_media(context.local_media_path, context.validation.media_kind)
    context.shared["metadata_probe"] = metadata

    exif = metadata.get("exif") or {}
    make = str(exif.get("Make") or "").strip()
    model = str(exif.get("Model") or "").strip()
    software = str(exif.get("Software") or exif.get("CreatorTool") or "").strip()
    date_original = str(
        exif.get("DateTimeOriginal") or exif.get("CreateDate") or exif.get("DateTime") or ""
    ).strip()
    metadata_density = min(len(exif) / 12, 1.0)
    camera_signature_strength = 0.0

    evidence_items: list[LayerEvidence] = []
    warnings: list[str] = []
    edit_category = None

    if make or model:
        camera_signature_strength += 0.35
        evidence_items.append(
            LayerEvidence(
                title="Camera manufacturer tags present",
                detail=f"Detected device metadata: make='{make or 'unknown'}', model='{model or 'unknown'}'.",
                severity=Severity.LOW,
                signal=EvidenceSignal.SUPPORTS_AUTHENTICITY,
            )
        )
    if date_original:
        camera_signature_strength += 0.2
        evidence_items.append(
            LayerEvidence(
                title="Capture timestamp present",
                detail=f"Capture-oriented timestamp field found: '{date_original}'.",
                severity=Severity.LOW,
                signal=EvidenceSignal.SUPPORTS_AUTHENTICITY,
            )
        )
    if metadata_density >= 0.3:
        camera_signature_strength += 0.15

    lowered_software = software.lower()
    if any(keyword in lowered_software for keyword in GENERATIVE_SOFTWARE_KEYWORDS):
        edit_category = "generative"
        evidence_items.append(
            LayerEvidence(
                title="Generative software tag detected",
                detail=f"Metadata references software '{software}', which is commonly associated with synthetic media generation.",
                severity=Severity.HIGH,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
            )
        )
        camera_signature_strength -= 0.3
    elif any(keyword in lowered_software for keyword in EDITOR_SOFTWARE_KEYWORDS):
        edit_category = "editor"
        evidence_items.append(
            LayerEvidence(
                title="Editing software tag detected",
                detail=f"Metadata references software '{software}', suggesting the asset may have been post-processed.",
                severity=Severity.MEDIUM,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
            )
        )
        camera_signature_strength -= 0.15

    width = int(metadata.get("width") or 0)
    height = int(metadata.get("height") or 0)
    if width > 0 and height > 0:
        camera_signature_strength += 0.1
    else:
        warnings.append("Media dimensions could not be reliably determined.")

    if not exif and context.validation.media_kind.value == "image":
        warnings.append(
            "Image lacks EXIF metadata; that is common after reshares but reduces provenance strength."
        )
        evidence_items.append(
            LayerEvidence(
                title="Sparse or stripped metadata",
                detail="No EXIF block was found on the uploaded image.",
                severity=Severity.MEDIUM,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
            )
        )
        camera_signature_strength -= 0.12

    if context.validation.media_kind.value == "video":
        fps = metadata.get("fps")
        if fps:
            camera_signature_strength += 0.05
        else:
            warnings.append("Video frame rate could not be confirmed from local probing.")

    camera_signature_strength = max(0.0, min(camera_signature_strength, 1.0))
    score_signal = max(0.05, min(0.95, 0.45 + (camera_signature_strength * 0.4)))
    confidence = min(
        0.9, 0.45 + metadata_density * 0.4 + (0.1 if metadata.get("probe_source") else 0.0)
    )
    summary = (
        f"Metadata layer inspected {context.validation.media_kind.value} structure, EXIF/container fields, "
        f"and provenance hints. Camera signature strength is {camera_signature_strength:.2f}."
    )

    return LayerExecutionResult(
        layer_key=LayerKey.L1_METADATA,
        status=LayerStatus.WARNING if warnings else LayerStatus.COMPLETED,
        summary=summary,
        score_signal=score_signal,
        confidence=confidence,
        warnings=warnings,
        evidence_items=evidence_items,
        details={
            **metadata,
            "camera_signature_strength": round(camera_signature_strength, 4),
            "edit_software_detected": software or None,
            "edit_software_category": edit_category,
            "metadata_density": round(metadata_density, 4),
        },
    )
