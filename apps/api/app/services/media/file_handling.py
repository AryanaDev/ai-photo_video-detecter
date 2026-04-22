from __future__ import annotations

import hashlib
import mimetypes
import shutil
import tempfile
from pathlib import Path

import cv2
from PIL import Image, UnidentifiedImageError

from app.models.domain import FileValidationResult, MediaKind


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


def detect_media_kind(path: Path) -> tuple[MediaKind, str]:
    guessed_mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    try:
        with Image.open(path) as image:
            image.verify()
        return MediaKind.IMAGE, guessed_mime if guessed_mime.startswith("image/") else "image/jpeg"
    except (UnidentifiedImageError, OSError):
        pass

    capture = cv2.VideoCapture(str(path))
    try:
        if capture.isOpened():
            ok, _ = capture.read()
            if ok:
                return MediaKind.VIDEO, guessed_mime if guessed_mime.startswith(
                    "video/"
                ) else "video/mp4"
    finally:
        capture.release()

    raise MediaValidationError("File is neither a decodable image nor a readable video")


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

    actual_kind, detected_mime = detect_media_kind(path)
    if actual_kind != expected_media_kind:
        raise MediaValidationError(
            f"Expected media kind '{expected_media_kind.value}' but detected '{actual_kind.value}'"
        )
    if declared_mime_type and "/" in declared_mime_type:
        declared_top_level = declared_mime_type.split("/", 1)[0]
        detected_top_level = detected_mime.split("/", 1)[0]
        if declared_top_level != detected_top_level:
            raise MediaValidationError(
                f"Declared MIME type '{declared_mime_type}' conflicts with detected '{detected_mime}'"
            )

    return FileValidationResult(
        media_kind=actual_kind,
        mime_type=detected_mime,
        extension=path.suffix.lower(),
        size_bytes=size_bytes,
        sha256=sha256_file(path),
    )
