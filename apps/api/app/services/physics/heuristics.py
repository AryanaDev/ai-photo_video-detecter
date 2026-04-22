from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from app.models.domain import MediaKind
from app.services.visual.heuristics import sample_video_frames


def _load_frames(path: Path, media_kind: MediaKind) -> list[np.ndarray]:
    if media_kind == MediaKind.IMAGE:
        with Image.open(path) as image:
            return [np.asarray(image.convert("RGB"))]
    return sample_video_frames(path, max_frames=8)


def _moire_score(gray: np.ndarray) -> float:
    spectrum = np.fft.fftshift(np.fft.fft2(gray.astype(np.float32) / 255.0))
    magnitude = np.abs(spectrum)
    rows, cols = gray.shape
    center_y, center_x = rows // 2, cols // 2
    magnitude[center_y - 4 : center_y + 5, center_x - 4 : center_x + 5] = 0.0
    horizontal_line = magnitude[center_y, :]
    vertical_line = magnitude[:, center_x]
    peak = max(horizontal_line.max(), vertical_line.max())
    baseline = float(np.median(magnitude) + 1e-6)
    return float(np.clip((peak / baseline - 8.0) / 20.0, 0.0, 1.0))


def _pixel_grid_score(gray: np.ndarray) -> float:
    row_signal = gray.mean(axis=1) - gray.mean()
    col_signal = gray.mean(axis=0) - gray.mean()
    row_fft = np.abs(np.fft.rfft(row_signal))
    col_fft = np.abs(np.fft.rfft(col_signal))
    row_peak = float(np.max(row_fft[3:])) if row_fft.shape[0] > 3 else 0.0
    col_peak = float(np.max(col_fft[3:])) if col_fft.shape[0] > 3 else 0.0
    baseline = float(np.median(np.concatenate([row_fft[1:], col_fft[1:]])) + 1e-6)
    return float(np.clip((max(row_peak, col_peak) / baseline - 5.0) / 12.0, 0.0, 1.0))


def _blockiness_score(gray: np.ndarray) -> float:
    vertical_diff = np.abs(np.diff(gray.astype(np.float32), axis=1))
    horizontal_diff = np.abs(np.diff(gray.astype(np.float32), axis=0))
    boundary_v = vertical_diff[:, 7::8].mean() if gray.shape[1] > 8 else 0.0
    boundary_h = horizontal_diff[7::8, :].mean() if gray.shape[0] > 8 else 0.0
    background = (vertical_diff.mean() + horizontal_diff.mean()) / 2 + 1e-6
    return float(np.clip(((boundary_v + boundary_h) / 2) / background - 1.2, 0.0, 1.0))


def _brightness_pulse_score(frames: list[np.ndarray]) -> float:
    if len(frames) < 4:
        return 0.0
    brightness = np.array([frame.mean() / 255.0 for frame in frames], dtype=np.float32)
    pulse = np.abs(np.diff(brightness))
    return float(np.clip(np.std(pulse) / 0.05, 0.0, 1.0))


def analyze_screen_reality(path: Path, media_kind: MediaKind) -> dict[str, float | int]:
    frames = _load_frames(path, media_kind)
    if not frames:
        return {
            "frame_count": 0,
            "moire_score": 0.0,
            "pixel_grid_score": 0.0,
            "compression_fingerprint_score": 0.0,
            "brightness_pulse_score": 0.0,
            "screen_recapture_risk": 0.5,
        }

    gray_frames = [cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) for frame in frames]
    moire_score = float(np.mean([_moire_score(gray) for gray in gray_frames]))
    pixel_grid_score = float(np.mean([_pixel_grid_score(gray) for gray in gray_frames]))
    compression_score = float(np.mean([_blockiness_score(gray) for gray in gray_frames]))
    brightness_pulse_score = _brightness_pulse_score(frames)
    screen_recapture_risk = float(
        np.clip(
            np.mean([moire_score, pixel_grid_score, compression_score, brightness_pulse_score]),
            0.0,
            1.0,
        )
    )

    return {
        "frame_count": len(frames),
        "moire_score": round(moire_score, 4),
        "pixel_grid_score": round(pixel_grid_score, 4),
        "compression_fingerprint_score": round(compression_score, 4),
        "brightness_pulse_score": round(brightness_pulse_score, 4),
        "screen_recapture_risk": round(screen_recapture_risk, 4),
    }
