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


def find_ffprobe_executable() -> str | None:
    return shutil.which("ffprobe")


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


def _parse_fraction(value: str | None) -> float | None:
    if not value:
        return None
    if "/" not in value:
        try:
            return float(value)
        except ValueError:
            return None
    numerator, denominator = value.split("/", 1)
    try:
        denominator_value = float(denominator)
        if denominator_value == 0:
            return None
        return float(numerator) / denominator_value
    except ValueError:
        return None


def probe_with_ffprobe(path: Path) -> dict[str, Any] | None:
    ffprobe = find_ffprobe_executable()
    if not ffprobe:
        return None

    process = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if process.returncode != 0 or not process.stdout.strip():
        return None

    try:
        payload = json.loads(process.stdout)
    except json.JSONDecodeError:
        return None

    format_info = payload.get("format") or {}
    streams = payload.get("streams") or []
    video_stream = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio_stream = next((item for item in streams if item.get("codec_type") == "audio"), None)

    return {
        "container_format": format_info.get("format_name"),
        "duration_seconds": float(format_info["duration"]) if format_info.get("duration") else None,
        "bitrate_kbps": round(float(format_info["bit_rate"]) / 1000, 3)
        if format_info.get("bit_rate")
        else None,
        "video_codec": video_stream.get("codec_name") if video_stream else None,
        "audio_codec": audio_stream.get("codec_name") if audio_stream else None,
        "frame_rate": _parse_fraction(
            str(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "")
        )
        if video_stream
        else None,
        "encoder": (format_info.get("tags") or {}).get("encoder"),
        "audio_sample_rate": int(audio_stream["sample_rate"])
        if audio_stream and str(audio_stream.get("sample_rate") or "").isdigit()
        else None,
        "audio_channels": int(audio_stream["channels"])
        if audio_stream and str(audio_stream.get("channels") or "").isdigit()
        else None,
        "has_audio": audio_stream is not None,
        "has_video": video_stream is not None,
        "probe_tool": "ffprobe",
    }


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
        "probe_warnings": [],
    }

    if media_kind == MediaKind.IMAGE:
        pillow_exif: dict[str, Any] = {}
        try:
            with Image.open(path) as image:
                base.update(
                    {
                        "format": image.format,
                        "width": image.width,
                        "height": image.height,
                        "mode": image.mode,
                        "png_text_chunks": sorted(image.text.keys()) if hasattr(image, "text") else [],
                    }
                )
            pillow_exif = _extract_image_exif(path)
            if pillow_exif:
                base["probe_source"].append("pillow-exif")
        except OSError as exc:
            base["probe_warnings"].append(
                f"Built-in image decoding could not read this file format completely: {exc}"
            )
        exiftool_exif = try_exiftool(path)
        if exiftool_exif:
            base["probe_source"].append("exiftool")
        else:
            base["probe_warnings"].append("exiftool unavailable; using built-in metadata probing only.")
        base["exif"] = exiftool_exif or pillow_exif
        return base

    cv2_probe = _probe_video_with_cv2(path)
    ffprobe_data = probe_with_ffprobe(path)
    ffmpeg_probe = probe_with_ffmpeg(path)
    base["probe_source"].append("opencv")
    if ffprobe_data:
        base["probe_source"].append("ffprobe")
    else:
        base["probe_warnings"].append("ffprobe unavailable; using fallback video metadata probing.")
    if ffmpeg_probe:
        base["probe_source"].append("ffmpeg")
    base.update(cv2_probe)
    if ffprobe_data:
        base.update(ffprobe_data)
    if ffmpeg_probe:
        base.update(ffmpeg_probe)
    return base
