from __future__ import annotations

from pathlib import Path

from app.models.domain import (
    EvidenceSignal,
    LayerEvidence,
    LayerExecutionResult,
    LayerKey,
    LayerStatus,
    Severity,
)
from app.services.media.probe import probe_media
from app.services.pipeline.cache import (
    get_cached_layer_result,
    make_layer_cache_key,
    store_cached_layer_result,
)
from app.services.pipeline.types import PipelineContext

GENERATOR_TAGS = {
    "Stable Diffusion": ("stable diffusion", "sdxl"),
    "Midjourney": ("midjourney",),
    "DALL-E": ("dall-e", "dalle"),
    "ComfyUI": ("comfyui",),
    "Automatic1111": ("automatic1111", "a1111"),
    "Leonardo": ("leonardo",),
    "Firefly": ("firefly",),
    "Runway": ("runway",),
    "Pika": ("pika",),
    "Kling": ("kling",),
}

EDITOR_TAGS = {
    "Photoshop": ("photoshop",),
    "Lightroom": ("lightroom",),
    "CapCut": ("capcut",),
    "Premiere": ("premiere",),
    "Final Cut": ("final cut", "finalcut", "fcpx"),
    "Canva": ("canva",),
}

SOCIAL_TAGS = {
    "Instagram": ("instagram",),
    "WhatsApp": ("whatsapp",),
    "Telegram": ("telegram",),
    "TikTok": ("tiktok",),
}

C2PA_HINTS = ("c2pa", "jumb", "manifeststore", "assertionstore")
EDIT_HISTORY_FIELDS = (
    "HistoryAction",
    "HistorySoftwareAgent",
    "HistoryParameters",
    "EditHistory",
    "ProcessingSoftware",
)
CAMERA_FIELDS = ("Make", "Model", "LensModel", "FNumber", "FocalLength", "DateTimeOriginal")


def _read_embedded_text(path: Path, *, limit: int = 2_000_000) -> str:
    try:
        with path.open("rb") as handle:
            return handle.read(limit).decode("utf-8", errors="ignore").lower()
    except OSError:
        return ""


def _detect_keywords(text: str, mapping: dict[str, tuple[str, ...]]) -> list[str]:
    hits = [label for label, needles in mapping.items() if any(needle in text for needle in needles)]
    return sorted(set(hits))


def _metadata_value(exif: dict[str, object], *keys: str) -> str | None:
    for key in keys:
        value = exif.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def _metadata_score(
    *,
    exif_present: bool,
    camera_field_count: int,
    generator_tags: list[str],
    editor_tags: list[str],
    social_tags: list[str],
    xmp_present: bool,
    c2pa_hint_present: bool,
) -> tuple[float, float, float]:
    camera_support = min(camera_field_count / len(CAMERA_FIELDS), 1.0)
    stripped_metadata_risk = 0.85 if not exif_present else max(0.0, 0.48 - (camera_support * 0.28))
    authenticity = max(
        0.0,
        min(
            1.0,
            (0.18 if exif_present else 0.0)
            + (camera_support * 0.46)
            + (0.08 if xmp_present else 0.0)
            + (0.12 if c2pa_hint_present else 0.0)
            - (0.42 if generator_tags else 0.0)
            - (0.18 if editor_tags else 0.0),
        ),
    )
    manipulation = max(
        0.0,
        min(
            1.0,
            (0.92 if generator_tags else 0.0)
            or (0.7 if editor_tags else 0.0)
            or (0.28 if social_tags else 0.0)
            or (0.34 if stripped_metadata_risk >= 0.7 else 0.0),
        ),
    )
    return authenticity, manipulation, stripped_metadata_risk


def run_metadata_layer(context: PipelineContext) -> LayerExecutionResult:
    model_version = context.session.session.model_version or "unversioned"
    cache_key = make_layer_cache_key(
        layer_name=LayerKey.L1_METADATA.value,
        sha256=context.validation.sha256,
        model_version=model_version,
    )
    cached = get_cached_layer_result(cache_key)
    if cached is not None:
        context.shared["metadata_probe"] = cached.details
        context.shared["metadata_details"] = cached.details
        return cached

    metadata = probe_media(context.local_media_path, context.validation.media_kind)
    context.shared["metadata_probe"] = metadata

    exif = metadata.get("exif") or {}
    raw_text = _read_embedded_text(context.local_media_path)
    metadata_text = " ".join(str(value) for value in exif.values()).lower()
    combined_text = f"{metadata_text}\n{raw_text}"

    camera_make = _metadata_value(exif, "Make")
    camera_model = _metadata_value(exif, "Model")
    lens_info = _metadata_value(exif, "LensModel", "LensInfo")
    timestamp = _metadata_value(
        exif,
        "DateTimeOriginal",
        "CreateDate",
        "SubSecDateTimeOriginal",
        "DateTime",
        "ModifyDate",
    )
    gps_present = any(exif.get(key) for key in ("GPSInfo", "GPSLatitude", "GPSLongitude"))
    orientation = _metadata_value(exif, "Orientation")
    software_tag = _metadata_value(exif, "Software", "CreatorTool", "EncodingSettings", "Encoder")
    edit_history_tags = [
        f"{field}:{str(exif[field]).strip()}"
        for field in EDIT_HISTORY_FIELDS
        if exif.get(field)
    ]
    xmp_present = "<x:xmpmeta" in combined_text or any("xmp" in str(key).lower() for key in exif.keys())
    png_text_chunks = list(metadata.get("png_text_chunks") or [])
    heic_metadata_present = context.validation.extension in {"heic", "heif"} and bool(exif)
    c2pa_hint_present = any(marker in combined_text for marker in C2PA_HINTS)
    generator_tags = _detect_keywords(combined_text, GENERATOR_TAGS)
    editor_tags = _detect_keywords(combined_text, EDITOR_TAGS)
    social_recompression_tags = _detect_keywords(combined_text, SOCIAL_TAGS)
    camera_field_count = sum(1 for key in CAMERA_FIELDS if exif.get(key))
    exif_present = bool(exif)
    software_category = "unknown"
    if generator_tags:
        software_category = "generative"
    elif editor_tags:
        software_category = "editor"
    elif social_recompression_tags:
        software_category = "social_export"
    elif software_tag:
        software_category = "camera_or_generic"
    metadata_field_count = sum(
        1
        for value in (
            camera_make,
            camera_model,
            lens_info,
            timestamp,
            orientation,
            software_tag,
        )
        if value
    ) + (1 if gps_present else 0)

    metadata_authenticity_score, metadata_manipulation_risk, stripped_metadata_risk = _metadata_score(
        exif_present=exif_present,
        camera_field_count=camera_field_count,
        generator_tags=generator_tags,
        editor_tags=editor_tags,
        social_tags=social_recompression_tags,
        xmp_present=xmp_present,
        c2pa_hint_present=c2pa_hint_present,
    )

    warnings = list(metadata.get("probe_warnings") or [])
    if context.validation.media_kind.value == "image" and not exif_present:
        warnings.append("Camera EXIF metadata was not found.")
    if context.validation.extension in {"heic", "heif"} and not exif_present:
        warnings.append("HEIC/HEIF metadata support is partial without exiftool.")

    evidence_items: list[LayerEvidence] = []
    if camera_make or camera_model:
        evidence_items.append(
            LayerEvidence(
                title="Camera metadata present",
                detail=(
                    f"Camera make/model metadata is present"
                    f" ({camera_make or 'unknown'} / {camera_model or 'unknown'})."
                ),
                severity=Severity.LOW,
                signal=EvidenceSignal.SUPPORTS_AUTHENTICITY,
                metric_value=round(metadata_authenticity_score, 4),
            )
        )
    if generator_tags:
        evidence_items.append(
            LayerEvidence(
                title="AI generator metadata tag detected",
                detail=f"Metadata references generator tooling: {', '.join(generator_tags)}.",
                severity=Severity.HIGH,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
                metric_value=0.94,
            )
        )
    if editor_tags:
        evidence_items.append(
            LayerEvidence(
                title="Editing/export metadata tag detected",
                detail=f"Metadata references editing/export tooling: {', '.join(editor_tags)}.",
                severity=Severity.MEDIUM,
                signal=EvidenceSignal.SUPPORTS_SUSPICION,
                metric_value=0.78,
            )
        )
    if social_recompression_tags:
        evidence_items.append(
            LayerEvidence(
                title="Social recompression hint detected",
                detail=f"Metadata contains social/export hints: {', '.join(social_recompression_tags)}.",
                severity=Severity.LOW,
                signal=EvidenceSignal.NEUTRAL,
                metric_value=0.35,
            )
        )

    status = LayerStatus.WARNING if warnings else LayerStatus.COMPLETED
    summary = (
        "Metadata layer inspected EXIF/container fields, software tags, timestamps, XMP/PNG text, "
        "and provenance-adjacent markers."
    )

    result = LayerExecutionResult(
        layer_key=LayerKey.L1_METADATA,
        status=status,
        summary=summary,
        score_signal=max(
            0.05,
            min(
                0.95,
                0.5 + ((metadata_authenticity_score - metadata_manipulation_risk) * 0.5),
            ),
        ),
        confidence=min(
            0.94,
            0.25
            + (0.24 if exif_present else 0.0)
            + (0.18 if camera_field_count >= 2 else 0.0)
            + (0.12 if metadata.get("probe_source") else 0.0),
        ),
        warnings=warnings,
        evidence_items=evidence_items,
        details={
            **metadata,
            "exif_present": exif_present,
            "camera_make": camera_make,
            "camera_model": camera_model,
            "lens_info": lens_info,
            "timestamp": timestamp,
            "gps_present": gps_present,
            "orientation": orientation,
            "software_tag": software_tag,
            "edit_history_tags": edit_history_tags,
            "xmp_present": xmp_present,
            "png_text_chunks": png_text_chunks,
            "heic_metadata_present": heic_metadata_present,
            "c2pa_hint_present": c2pa_hint_present,
            "video_container": metadata.get("container_format"),
            "video_codec": metadata.get("video_codec") or metadata.get("codec_hint"),
            "audio_codec": metadata.get("audio_codec"),
            "frame_rate": metadata.get("frame_rate") or metadata.get("fps"),
            "bitrate_kbps": metadata.get("bitrate_kbps"),
            "encoder": metadata.get("encoder"),
            "audio_sample_rate": metadata.get("audio_sample_rate"),
            "audio_channels": metadata.get("audio_channels"),
            "generator_tags": generator_tags,
            "editor_tags": editor_tags,
            "social_recompression_tags": social_recompression_tags,
            "edit_software_category": software_category,
            "metadata_field_count": metadata_field_count,
            "camera_signature_strength": round(metadata_authenticity_score, 4),
            "metadata_authenticity_score": round(metadata_authenticity_score, 4),
            "metadata_manipulation_risk": round(metadata_manipulation_risk, 4),
            "stripped_metadata_risk": round(stripped_metadata_risk, 4),
        },
    )
    context.shared["metadata_probe"] = result.details
    context.shared["metadata_details"] = result.details
    store_cached_layer_result(cache_key, result)
    return result
