from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from app.models.domain import MediaKind
from app.services.visual.heuristics import load_image_array, sample_video_frames


def _load_frames(path: Path, media_kind: MediaKind) -> list[np.ndarray]:
    if media_kind == MediaKind.IMAGE:
        return [load_image_array(path)]
    return sample_video_frames(path, max_frames=8)


def _periodic_peak_score(signal: np.ndarray, *, min_period: int = 2, max_period: int = 12) -> float:
    centered = signal.astype(np.float32) - float(np.mean(signal))
    if centered.size < (max_period * 2):
        return 0.0
    spectrum = np.abs(np.fft.rfft(centered))
    freqs = np.fft.rfftfreq(centered.size, d=1.0)
    mask = (freqs >= (1.0 / max_period)) & (freqs <= (1.0 / min_period))
    if not np.any(mask):
        return 0.0
    selected = spectrum[mask]
    baseline = float(np.median(selected) + 1e-6)
    peak = float(np.percentile(selected, 99.5))
    return float(np.clip((peak / baseline - 5.5) / 10.0, 0.0, 1.0))


def _grid_periodicity_score(gray: np.ndarray) -> float:
    small = cv2.resize(gray, (512, 512), interpolation=cv2.INTER_AREA)
    vertical_edges = np.abs(np.diff(small.astype(np.float32), axis=1))
    horizontal_edges = np.abs(np.diff(small.astype(np.float32), axis=0))
    column_signal = vertical_edges.mean(axis=0)
    row_signal = horizontal_edges.mean(axis=1)
    return float(
        max(
            _periodic_peak_score(column_signal),
            _periodic_peak_score(row_signal),
        )
    )


def _moire_score(gray: np.ndarray) -> float:
    small = cv2.resize(gray, (256, 256), interpolation=cv2.INTER_AREA)
    centered = small.astype(np.float32) / 255.0
    centered -= float(np.mean(centered))
    spectrum = np.fft.fftshift(np.fft.fft2(centered))
    magnitude = np.log1p(np.abs(spectrum))
    rows, cols = magnitude.shape
    center_y, center_x = rows // 2, cols // 2

    yy, xx = np.ogrid[:rows, :cols]
    radius = np.sqrt((yy - center_y) ** 2 + (xx - center_x) ** 2)
    normalized_radius = radius / max(center_x, center_y)
    ring_mask = (normalized_radius >= 0.16) & (normalized_radius <= 0.48)
    axis_mask = (np.abs(yy - center_y) <= 6) | (np.abs(xx - center_x) <= 6)
    mask = ring_mask & ~axis_mask
    if not np.any(mask):
        return 0.0

    selected = magnitude[mask]
    baseline = float(np.median(selected) + 1e-6)
    peak = float(np.percentile(selected, 99.9))
    return float(np.clip((peak / baseline - 2.8) / 3.6, 0.0, 1.0))


def _subpixel_color_score(frame: np.ndarray) -> float:
    rgb = frame.astype(np.float32) / 255.0
    rg = rgb[:, :, 0] - rgb[:, :, 1]
    bg = rgb[:, :, 2] - rgb[:, :, 1]

    vertical_signal = np.mean(np.abs(np.diff(rg, axis=1)), axis=0)
    vertical_signal = vertical_signal + np.mean(np.abs(np.diff(bg, axis=1)), axis=0)
    horizontal_signal = np.mean(np.abs(np.diff(rg, axis=0)), axis=1)
    horizontal_signal = horizontal_signal + np.mean(np.abs(np.diff(bg, axis=0)), axis=1)

    return float(
        max(
            _periodic_peak_score(vertical_signal),
            _periodic_peak_score(horizontal_signal),
        )
    )


def _compression_blockiness_score(gray: np.ndarray) -> float:
    vertical_diff = np.abs(np.diff(gray.astype(np.float32), axis=1))
    horizontal_diff = np.abs(np.diff(gray.astype(np.float32), axis=0))
    boundary_v = float(vertical_diff[:, 7::8].mean()) if gray.shape[1] > 8 else 0.0
    boundary_h = float(horizontal_diff[7::8, :].mean()) if gray.shape[0] > 8 else 0.0
    background = float((vertical_diff.mean() + horizontal_diff.mean()) / 2.0 + 1e-6)
    return float(np.clip((((boundary_v + boundary_h) / 2.0) / background - 1.28) / 0.95, 0.0, 1.0))


def _refresh_band_score(frames: list[np.ndarray]) -> float:
    if len(frames) < 4:
        return 0.0
    row_profiles = np.stack(
        [
            cv2.resize(frame, (256, 256), interpolation=cv2.INTER_AREA).mean(axis=2).mean(axis=1)
            / 255.0
            for frame in frames
        ],
        axis=0,
    )
    row_variation = float(np.mean(np.std(row_profiles, axis=0)))
    global_brightness = np.array([frame.mean() / 255.0 for frame in frames], dtype=np.float32)
    global_variation = float(np.std(global_brightness) + 1e-6)
    return float(np.clip((row_variation / global_variation - 1.6) / 2.8, 0.0, 1.0))


def analyze_screen_reality(path: Path, media_kind: MediaKind) -> dict[str, float | int]:
    frames = _load_frames(path, media_kind)
    if not frames:
        return {
            "frame_count": 0,
            "grid_periodicity_score": 0.0,
            "moire_score": 0.0,
            "subpixel_color_score": 0.0,
            "compression_fingerprint_score": 0.0,
            "refresh_band_score": 0.0,
            "aligned_signal_count": 0,
            "screen_recapture_risk": 0.5,
        }

    gray_frames = [cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) for frame in frames]
    grid_score = float(np.mean([_grid_periodicity_score(gray) for gray in gray_frames]))
    moire_score = float(np.mean([_moire_score(gray) for gray in gray_frames]))
    subpixel_score = float(np.mean([_subpixel_color_score(frame) for frame in frames]))
    compression_score = float(np.mean([_compression_blockiness_score(gray) for gray in gray_frames]))
    refresh_score = _refresh_band_score(frames)

    strong_signals = [grid_score, moire_score, subpixel_score, refresh_score]
    aligned_signal_count = sum(score >= 0.55 for score in strong_signals)
    base_risk = (
        (grid_score * 0.36)
        + (moire_score * 0.3)
        + (subpixel_score * 0.18)
        + (refresh_score * 0.1)
        + (compression_score * 0.06)
    )
    if aligned_signal_count == 0:
        screen_recapture_risk = min(base_risk * 0.55, 0.38)
    elif aligned_signal_count == 1:
        screen_recapture_risk = min(base_risk * 0.8, 0.68)
    else:
        screen_recapture_risk = min(1.0, 0.12 + base_risk)

    return {
        "frame_count": len(frames),
        "grid_periodicity_score": round(grid_score, 4),
        "moire_score": round(moire_score, 4),
        "subpixel_color_score": round(subpixel_score, 4),
        "compression_fingerprint_score": round(compression_score, 4),
        "refresh_band_score": round(refresh_score, 4),
        "aligned_signal_count": aligned_signal_count,
        "screen_recapture_risk": round(float(screen_recapture_risk), 4),
    }
