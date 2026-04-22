from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from app.models.domain import MediaKind


def load_image_array(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"))


def sample_video_frames(path: Path, *, max_frames: int = 6) -> list[np.ndarray]:
    capture = cv2.VideoCapture(str(path))
    try:
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if frame_count <= 0:
            return []
        target_indices = np.linspace(
            0, max(frame_count - 1, 0), min(frame_count, max_frames), dtype=int
        )
        frames: list[np.ndarray] = []
        for index in target_indices:
            capture.set(cv2.CAP_PROP_POS_FRAMES, int(index))
            ok, frame = capture.read()
            if not ok:
                continue
            frames.append(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        return frames
    finally:
        capture.release()


def _high_frequency_ratio(gray: np.ndarray) -> float:
    gray_float = gray.astype(np.float32) / 255.0
    spectrum = np.fft.fftshift(np.fft.fft2(gray_float))
    magnitude = np.abs(spectrum)
    rows, cols = gray.shape
    yy, xx = np.ogrid[:rows, :cols]
    center_y, center_x = rows // 2, cols // 2
    radius = np.sqrt((yy - center_y) ** 2 + (xx - center_x) ** 2)
    max_radius = radius.max() or 1.0
    high_mask = radius > (max_radius * 0.38)
    return float(magnitude[high_mask].sum() / (magnitude.sum() + 1e-6))


def _autocorrelation_peak(gray: np.ndarray) -> float:
    resized = cv2.resize(gray, (128, 128), interpolation=cv2.INTER_AREA).astype(np.float32)
    resized -= resized.mean()
    spectrum = np.fft.fft2(resized)
    autocorr = np.fft.fftshift(np.fft.ifft2(np.abs(spectrum) ** 2).real)
    center = autocorr[64, 64] or 1.0
    normalized = autocorr / center
    normalized[60:68, 60:68] = 0.0
    return float(np.max(normalized))


def _edge_density_variation(gray: np.ndarray) -> float:
    edges = cv2.Canny(gray, 100, 200).astype(np.float32) / 255.0
    tiles: list[float] = []
    step_y = max(gray.shape[0] // 4, 1)
    step_x = max(gray.shape[1] // 4, 1)
    for y in range(0, gray.shape[0], step_y):
        for x in range(0, gray.shape[1], step_x):
            tiles.append(float(edges[y : y + step_y, x : x + step_x].mean()))
    return float(np.std(tiles)) if tiles else 0.0


def _temporal_brightness_flicker(frames: list[np.ndarray]) -> float:
    if len(frames) < 3:
        return 0.0
    brightness = np.array([frame.mean() / 255.0 for frame in frames], dtype=np.float32)
    return float(np.std(np.diff(brightness)))


def analyze_visual_artifacts(path: Path, media_kind: MediaKind) -> dict[str, float | int]:
    frames = (
        [load_image_array(path)] if media_kind == MediaKind.IMAGE else sample_video_frames(path)
    )
    if not frames:
        return {
            "frame_count": 0,
            "high_frequency_ratio": 0.0,
            "autocorrelation_peak": 0.0,
            "edge_density_variation": 0.0,
            "temporal_flicker_score": 0.0,
            "oversmoothing_risk": 0.0,
            "texture_repeat_risk": 0.0,
            "edge_inconsistency_risk": 0.0,
            "ai_artifact_risk": 0.5,
        }

    gray_frames = [cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) for frame in frames]
    high_freq_ratio = float(np.mean([_high_frequency_ratio(gray) for gray in gray_frames]))
    autocorr_peak = float(np.mean([_autocorrelation_peak(gray) for gray in gray_frames]))
    edge_density_variation = float(np.mean([_edge_density_variation(gray) for gray in gray_frames]))
    temporal_flicker_score = _temporal_brightness_flicker(frames)

    oversmoothing_risk = float(np.clip((0.23 - high_freq_ratio) / 0.15, 0.0, 1.0))
    texture_repeat_risk = float(np.clip((autocorr_peak - 0.18) / 0.55, 0.0, 1.0))
    edge_inconsistency_risk = float(np.clip((edge_density_variation - 0.04) / 0.12, 0.0, 1.0))
    ai_artifact_risk = float(
        np.clip(
            np.mean([oversmoothing_risk, texture_repeat_risk, edge_inconsistency_risk]),
            0.0,
            1.0,
        )
    )

    return {
        "frame_count": len(frames),
        "high_frequency_ratio": round(high_freq_ratio, 4),
        "autocorrelation_peak": round(autocorr_peak, 4),
        "edge_density_variation": round(edge_density_variation, 4),
        "temporal_flicker_score": round(temporal_flicker_score, 4),
        "oversmoothing_risk": round(oversmoothing_risk, 4),
        "texture_repeat_risk": round(texture_repeat_risk, 4),
        "edge_inconsistency_risk": round(edge_inconsistency_risk, 4),
        "ai_artifact_risk": round(ai_artifact_risk, 4),
    }
