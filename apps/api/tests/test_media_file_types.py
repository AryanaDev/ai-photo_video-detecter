from __future__ import annotations

from pathlib import Path

import pytest

from app.models.domain import MediaKind
from app.services.media.file_handling import MediaValidationError, validate_media_file
from app.services.media.file_types import UNSUPPORTED_MEDIA_MESSAGE


def _write_bytes(path: Path, payload: bytes) -> Path:
    path.write_bytes(payload)
    return path


def test_jpg_is_accepted(fixture_root: Path) -> None:
    path = fixture_root / "images" / "camera_like.jpg"
    result = validate_media_file(path, MediaKind.IMAGE, "image/jpeg", 10_000_000)
    assert result.extension == "jpg"
    assert result.mime_type == "image/jpeg"


def test_png_is_accepted(tmp_path: Path) -> None:
    path = _write_bytes(
        tmp_path / "sample.png",
        b"\x89PNG\r\n\x1a\nminimal-png",
    )
    result = validate_media_file(path, MediaKind.IMAGE, "image/png", 10_000_000)
    assert result.extension == "png"
    assert result.mime_type == "image/png"


def test_mp4_is_accepted(tmp_path: Path) -> None:
    path = _write_bytes(
        tmp_path / "sample.mp4",
        b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2",
    )
    result = validate_media_file(path, MediaKind.VIDEO, "video/mp4", 10_000_000)
    assert result.extension == "mp4"
    assert result.mime_type == "video/mp4"


def test_unsupported_file_is_rejected(tmp_path: Path) -> None:
    path = _write_bytes(tmp_path / "sample.gif", b"GIF89a")
    with pytest.raises(MediaValidationError, match=UNSUPPORTED_MEDIA_MESSAGE):
        validate_media_file(path, MediaKind.IMAGE, "image/gif", 10_000_000)
