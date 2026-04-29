from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.models.domain import MediaKind

UNSUPPORTED_MEDIA_MESSAGE = (
    "Unsupported file type. Please upload JPG, PNG, WEBP, HEIC, MP4, MOV, or WEBM."
)

IMAGE_EXTENSION_TO_MIME = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "heic": "image/heic",
    "heif": "image/heif",
}

VIDEO_EXTENSION_TO_MIME = {
    "mp4": "video/mp4",
    "mov": "video/quicktime",
    "webm": "video/webm",
}

MIME_ALIASES = {
    "image/jpg": "image/jpeg",
    "image/pjpeg": "image/jpeg",
    "image/x-png": "image/png",
    "image/heic-sequence": "image/heic",
    "image/heif-sequence": "image/heif",
    "video/x-quicktime": "video/quicktime",
}

PERMITTED_TOP_LEVEL_FALLBACKS = {"application/octet-stream", "binary/octet-stream"}

MIME_TO_EXTENSION = {
    **{value: key for key, value in IMAGE_EXTENSION_TO_MIME.items()},
    **{value: key for key, value in VIDEO_EXTENSION_TO_MIME.items()},
}

SUPPORTED_EXTENSION_TO_KIND = {
    **{key: MediaKind.IMAGE for key in IMAGE_EXTENSION_TO_MIME},
    **{key: MediaKind.VIDEO for key in VIDEO_EXTENSION_TO_MIME},
}

SUPPORTED_MIME_TO_KIND = {
    **{value: MediaKind.IMAGE for value in IMAGE_EXTENSION_TO_MIME.values()},
    **{value: MediaKind.VIDEO for value in VIDEO_EXTENSION_TO_MIME.values()},
}


@dataclass(frozen=True, slots=True)
class ResolvedMediaType:
    media_kind: MediaKind
    extension: str
    mime_type: str


def normalize_extension(filename: str | Path | None) -> str | None:
    if filename is None:
        return None
    suffix = Path(str(filename)).suffix.lower().lstrip(".")
    return suffix or None


def normalize_mime(mime_type: str | None) -> str | None:
    if mime_type is None:
        return None
    normalized = mime_type.strip().lower()
    if not normalized:
        return None
    return MIME_ALIASES.get(normalized, normalized)


def canonical_mime_for_extension(extension: str) -> str | None:
    lowered = extension.lower()
    return IMAGE_EXTENSION_TO_MIME.get(lowered) or VIDEO_EXTENSION_TO_MIME.get(lowered)


def canonical_extension_for_mime(mime_type: str) -> str | None:
    normalized = normalize_mime(mime_type)
    if normalized is None:
        return None
    return MIME_TO_EXTENSION.get(normalized)


def resolve_media_type(
    *,
    filename: str | Path | None,
    declared_mime_type: str | None,
    expected_media_kind: MediaKind | None = None,
) -> ResolvedMediaType:
    extension = normalize_extension(filename)
    normalized_mime = normalize_mime(declared_mime_type)

    if extension is None or extension not in SUPPORTED_EXTENSION_TO_KIND:
        raise ValueError(UNSUPPORTED_MEDIA_MESSAGE)

    media_kind = SUPPORTED_EXTENSION_TO_KIND[extension]
    canonical_mime = canonical_mime_for_extension(extension)
    if canonical_mime is None:
        raise ValueError(UNSUPPORTED_MEDIA_MESSAGE)

    if expected_media_kind is not None and media_kind != expected_media_kind:
        raise ValueError(UNSUPPORTED_MEDIA_MESSAGE)

    if normalized_mime and normalized_mime not in PERMITTED_TOP_LEVEL_FALLBACKS:
        mime_kind = SUPPORTED_MIME_TO_KIND.get(normalized_mime)
        if mime_kind is None or mime_kind != media_kind:
            raise ValueError(UNSUPPORTED_MEDIA_MESSAGE)
        normalized_extension = canonical_extension_for_mime(normalized_mime)
        if normalized_extension is None:
            raise ValueError(UNSUPPORTED_MEDIA_MESSAGE)
        if media_kind == MediaKind.VIDEO and normalized_extension != extension:
            raise ValueError(UNSUPPORTED_MEDIA_MESSAGE)
        if media_kind == MediaKind.IMAGE and extension not in {
            normalized_extension,
            "jpg" if normalized_extension == "jpeg" else normalized_extension,
            "jpeg" if normalized_extension == "jpg" else normalized_extension,
        }:
            raise ValueError(UNSUPPORTED_MEDIA_MESSAGE)
        canonical_mime = normalized_mime

    return ResolvedMediaType(
        media_kind=media_kind,
        extension=extension,
        mime_type=canonical_mime,
    )
