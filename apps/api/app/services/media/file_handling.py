from __future__ import annotations

import hashlib
import shutil
import tempfile
from pathlib import Path

from app.models.domain import FileValidationResult, MediaKind
from app.services.media.file_types import (
    UNSUPPORTED_MEDIA_MESSAGE,
    resolve_media_type,
)


class MediaValidationError(RuntimeError):
    pass


def build_session_workspace(root: Path, session_id: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"{session_id}-", dir=root))


def cleanup_session_workspace(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


JPEG_SIGNATURE = b"\xFF\xD8\xFF"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
WEBP_SIGNATURE = (b"RIFF", b"WEBP")
WEBM_SIGNATURE = b"\x1A\x45\xDF\xA3"
ISO_BMFF_BRANDS = {
    b"isom",
    b"iso2",
    b"mp41",
    b"mp42",
    b"avc1",
    b"qt  ",
    b"heic",
    b"heix",
    b"hevc",
    b"hevx",
    b"heim",
    b"heis",
    b"mif1",
    b"msf1",
}


def _has_iso_bmff_brand(header: bytes, brands: set[bytes]) -> bool:
    if len(header) < 12 or header[4:8] != b"ftyp":
        return False
    major_brand = header[8:12]
    if major_brand in brands:
        return True
    compatible = {
        header[index : index + 4]
        for index in range(16, min(len(header), 64), 4)
        if header[index : index + 4]
    }
    return bool(compatible & brands)


def _is_supported_binary_signature(path: Path, media_kind: MediaKind, extension: str) -> bool:
    with path.open("rb") as handle:
        header = handle.read(64)
    if media_kind == MediaKind.IMAGE:
        if extension in {"jpg", "jpeg"}:
            return header.startswith(JPEG_SIGNATURE)
        if extension == "png":
            return header.startswith(PNG_SIGNATURE)
        if extension == "webp":
            return header.startswith(WEBP_SIGNATURE[0]) and header[8:12] == WEBP_SIGNATURE[1]
        if extension in {"heic", "heif"}:
            return _has_iso_bmff_brand(
                header,
                {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"},
            )
        return False

    if extension == "webm":
        return header.startswith(WEBM_SIGNATURE) and b"webm" in header.lower()
    if extension == "mov":
        return _has_iso_bmff_brand(header, {b"qt  "})
    if extension == "mp4":
        return _has_iso_bmff_brand(header, ISO_BMFF_BRANDS - {b"qt  "})
    return False


def validate_media_file(
    path: Path,
    expected_media_kind: MediaKind,
    declared_mime_type: str,
    max_bytes: int,
) -> FileValidationResult:
    size_bytes = path.stat().st_size
    if size_bytes <= 0:
        raise MediaValidationError("Uploaded file is empty")
    if size_bytes > max_bytes:
        raise MediaValidationError(f"Uploaded file exceeds the {max_bytes} byte limit")

    try:
        resolved = resolve_media_type(
            filename=path.name,
            declared_mime_type=declared_mime_type,
            expected_media_kind=expected_media_kind,
        )
    except ValueError as exc:
        detail = str(exc)
        raise MediaValidationError(detail or UNSUPPORTED_MEDIA_MESSAGE) from exc

    if not _is_supported_binary_signature(path, resolved.media_kind, resolved.extension):
        raise MediaValidationError("Uploaded file bytes do not match the declared media type")

    return FileValidationResult(
        media_kind=resolved.media_kind,
        mime_type=resolved.mime_type,
        extension=resolved.extension,
        size_bytes=size_bytes,
        sha256=sha256_file(path),
    )
