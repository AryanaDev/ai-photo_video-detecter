from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import cv2
import imageio_ffmpeg
from PIL import ExifTags, Image

from app.models.domain import MediaKind


def find_ffmpeg_executable() -> str | None:
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except RuntimeError:
        return None


def try_exiftool(path: Path) -> dict[str, Any] | None:
    exiftool = shutil.which("exiftool")
    if not exiftool:
        return None
    process = subprocess.run(
        [exiftool, "-json", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if process.returncode != 0:
        return None
    try:
        payload = json.loads(process.stdout)
        return payload[0] if payload else None
    except json.JSONDecodeError:
        return None


def _extract_image_exif(path: Path) -> dict[str, Any]:
    with Image.open(path) as image:
        exif = image.getexif()
        named_exif: dict[str, Any] = {}
        for key, value in exif.items():
            tag_name = ExifTags.TAGS.get(key, str(key))
            named_exif[tag_name] = value
        return named_exif


def _probe_video_with_cv2(path: Path) -> dict[str, Any]:
    capture = cv2.VideoCapture(str(path))
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        duration = round(frame_count / fps, 3) if fps > 0 else None
        fourcc = int(capture.get(cv2.CAP_PROP_FOURCC) or 0)
        codec = "".join(chr((fourcc >> (8 * offset)) & 0xFF) for offset in range(4)).strip("\x00")
        return {
            "fps": fps,
            "frame_count": frame_count,
            "width": width,
            "height": height,
            "duration_seconds": duration,
            "codec_hint": codec or None,
        }
    finally:
        capture.release()


def probe_with_ffmpeg(path: Path) -> dict[str, Any] | None:
    ffmpeg = find_ffmpeg_executable()
    if not ffmpeg:
        return None
    process = subprocess.run(
        [ffmpeg, "-i", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    output = process.stderr or process.stdout
    if not output:
        return None

    container_match = re.search(r"Input #0,\s*([^,]+(?:,[^,]+)*),", output)
    duration_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", output)
    bitrate_match = re.search(r"bitrate:\s*(\d+)\s*kb/s", output)
    has_audio = "Audio:" in output
    has_video = "Video:" in output
    container_format = container_match.group(1).strip() if container_match else None

    duration_seconds = None
    if duration_match:
        hours, minutes, seconds = duration_match.groups()
        duration_seconds = int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    return {
        "container_format": container_format,
        "duration_seconds": duration_seconds,
        "bitrate_kbps": int(bitrate_match.group(1)) if bitrate_match else None,
        "has_audio": has_audio,
        "has_video": has_video,
    }


def probe_media(path: Path, media_kind: MediaKind) -> dict[str, Any]:
    file_stats = path.stat()
    base: dict[str, Any] = {
        "filename": path.name,
        "extension": path.suffix.lower(),
        "file_size_bytes": file_stats.st_size,
        "modified_at": file_stats.st_mtime,
        "probe_source": [],
    }

    if media_kind == MediaKind.IMAGE:
        with Image.open(path) as image:
            base.update(
                {
                    "format": image.format,
                    "width": image.width,
                    "height": image.height,
                    "mode": image.mode,
                }
            )
        pillow_exif = _extract_image_exif(path)
        if pillow_exif:
            base["probe_source"].append("pillow-exif")
        exiftool_exif = try_exiftool(path)
        if exiftool_exif:
            base["probe_source"].append("exiftool")
        base["exif"] = exiftool_exif or pillow_exif
        return base

    cv2_probe = _probe_video_with_cv2(path)
    ffmpeg_probe = probe_with_ffmpeg(path)
    base["probe_source"].append("opencv")
    if ffmpeg_probe:
        base["probe_source"].append("ffmpeg")
    base.update(cv2_probe)
    if ffmpeg_probe:
        base.update(ffmpeg_probe)
    return base
