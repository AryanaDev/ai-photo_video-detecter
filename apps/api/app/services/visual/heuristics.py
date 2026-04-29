from __future__ import annotations

import csv
import shutil
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.models.domain import MediaKind

MAX_ANALYSIS_SIDE = 768
TEXT_COMPONENT_LIMIT = 96


def _resize_frame(frame: np.ndarray, max_side: int = MAX_ANALYSIS_SIDE) -> np.ndarray:
    height, width = frame.shape[:2]
    longest = max(height, width)
    if longest <= max_side:
        return frame
    scale = max_side / float(longest)
    resized = cv2.resize(
        frame,
        (max(1, int(width * scale)), max(1, int(height * scale))),
        interpolation=cv2.INTER_AREA,
    )
    return resized


def _to_gray(frame: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0


def load_image_array(path: Path, *, max_side: int = MAX_ANALYSIS_SIDE) -> np.ndarray:
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        frame = np.asarray(image)
    return _resize_frame(frame, max_side=max_side)


def sample_video_frames(
    path: Path,
    *,
    max_frames: int = 8,
    max_side: int = MAX_ANALYSIS_SIDE,
) -> list[np.ndarray]:
    capture = cv2.VideoCapture(str(path))
    frames: list[np.ndarray] = []
    try:
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if frame_count > 0:
            sample_count = min(max_frames, frame_count)
            sample_points = np.linspace(0, frame_count - 1, num=sample_count, dtype=int)
            seen_points: set[int] = set()
            for point in sample_points:
                if point in seen_points:
                    continue
                seen_points.add(point)
                capture.set(cv2.CAP_PROP_POS_FRAMES, int(point))
                ok, frame = capture.read()
                if not ok or frame is None:
                    continue
                frames.append(_resize_frame(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), max_side=max_side))
        else:
            while len(frames) < max_frames:
                ok, frame = capture.read()
                if not ok or frame is None:
                    break
                frames.append(_resize_frame(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), max_side=max_side))
    finally:
        capture.release()
    return frames


def _high_frequency_ratio(gray: np.ndarray) -> float:
    blurred = cv2.GaussianBlur(gray, (0, 0), 1.25)
    coarse = cv2.GaussianBlur(gray, (0, 0), 3.0)
    high = gray - blurred
    mid = blurred - coarse
    return float(np.mean(np.abs(high)) / (np.mean(np.abs(mid)) + 1e-6))


def _oversmoothing_score(gray: np.ndarray) -> tuple[float, float]:
    sharpness_ratio = _high_frequency_ratio(gray)
    score = float(np.clip((0.55 - sharpness_ratio) / 0.28, 0.0, 1.0))
    return sharpness_ratio, score


def _autocorrelation_peak(gray: np.ndarray) -> float:
    small = cv2.resize(gray, (256, 256), interpolation=cv2.INTER_AREA)
    centered = small - float(np.mean(small))
    spectrum = np.fft.fft2(centered)
    autocorr = np.fft.fftshift(np.fft.ifft2(np.abs(spectrum) ** 2).real)
    center_y, center_x = np.array(autocorr.shape) // 2
    autocorr /= float(autocorr[center_y, center_x] + 1e-6)
    autocorr[center_y - 9 : center_y + 10, center_x - 9 : center_x + 10] = 0.0
    return float(np.percentile(autocorr, 99.98))


def _clone_region_score(gray: np.ndarray) -> float:
    small = cv2.resize(gray, (240, 240), interpolation=cv2.INTER_AREA)
    block = 24
    patches: list[np.ndarray] = []
    positions: list[tuple[int, int]] = []
    for top in range(0, small.shape[0] - block + 1, block):
        for left in range(0, small.shape[1] - block + 1, block):
            patch = small[top : top + block, left : left + block].astype(np.float32)
            patch = patch - float(np.mean(patch))
            norm = float(np.linalg.norm(patch))
            if norm <= 1e-6:
                continue
            patches.append((patch / norm).reshape(-1))
            positions.append((top, left))
    if len(patches) < 6:
        return 0.0
    matrix = np.stack(patches, axis=0)
    similarity = matrix @ matrix.T
    np.fill_diagonal(similarity, -1.0)
    for index, (top, left) in enumerate(positions):
        for other_index in range(index + 1, len(positions)):
            other_top, other_left = positions[other_index]
            if abs(top - other_top) <= block and abs(left - other_left) <= block:
                similarity[index, other_index] = -1.0
                similarity[other_index, index] = -1.0
    top_matches = np.sort(similarity.ravel())[-8:]
    peak = float(np.mean(top_matches))
    return float(np.clip((peak - 0.84) / 0.12, 0.0, 1.0))


def _residual_noise_metrics(gray: np.ndarray) -> tuple[float, float, float]:
    residual = gray - cv2.GaussianBlur(gray, (0, 0), 0.9)
    residual_std = float(np.std(residual))
    absence_score = float(np.clip((0.017 - residual_std) / 0.01, 0.0, 1.0))

    block = 32
    block_stds: list[float] = []
    for top in range(0, residual.shape[0] - block + 1, block):
        for left in range(0, residual.shape[1] - block + 1, block):
            block_patch = residual[top : top + block, left : left + block]
            block_stds.append(float(np.std(block_patch)))
    if len(block_stds) < 4:
        return residual_std, absence_score, 0.0

    block_array = np.array(block_stds, dtype=np.float32)
    inconsistency = float(
        np.clip(
            (float(np.std(block_array)) / (float(np.median(block_array)) + 1e-6) - 0.35) / 0.75,
            0.0,
            1.0,
        )
    )
    return residual_std, absence_score, inconsistency


def _banding_score(gray: np.ndarray) -> float:
    gradient = cv2.Laplacian(gray, cv2.CV_32F, ksize=3)
    flat_mask = np.abs(gradient) < np.percentile(np.abs(gradient), 45)
    flat_pixels = (gray[flat_mask] * 255.0).astype(np.uint8)
    if flat_pixels.size < 512:
        return 0.0
    histogram = np.bincount(flat_pixels, minlength=256).astype(np.float32)
    occupied_ratio = float(np.count_nonzero(histogram) / 256.0)
    return float(np.clip((0.62 - occupied_ratio) / 0.28, 0.0, 1.0))


def _detail_inconsistency_score(gray: np.ndarray) -> float:
    laplacian = np.abs(cv2.Laplacian(gray, cv2.CV_32F, ksize=3))
    block = 32
    block_scores: list[float] = []
    for top in range(0, laplacian.shape[0] - block + 1, block):
        for left in range(0, laplacian.shape[1] - block + 1, block):
            block_scores.append(float(np.mean(laplacian[top : top + block, left : left + block])))
    if len(block_scores) < 4:
        return 0.0
    block_array = np.array(block_scores, dtype=np.float32)
    spread_ratio = float(np.percentile(block_array, 92) / (np.percentile(block_array, 12) + 1e-6))
    return float(np.clip((spread_ratio - 2.2) / 4.5, 0.0, 1.0))


def _estimate_text_components(gray: np.ndarray) -> int:
    inverted = cv2.bitwise_not((gray * 255.0).astype(np.uint8))
    thresholded = cv2.adaptiveThreshold(
        inverted,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        15,
    )
    component_count, _, stats, _ = cv2.connectedComponentsWithStats(thresholded, connectivity=8)
    candidates = 0
    for index in range(1, component_count):
        x, y, width, height, area = stats[index]
        if area < 12 or area > 2200:
            continue
        if width <= 2 or height <= 4:
            continue
        aspect_ratio = width / float(height)
        if 0.15 <= aspect_ratio <= 14.0:
            candidates += 1
    return min(candidates, TEXT_COMPONENT_LIMIT)


def _run_tesseract(path: Path) -> tuple[list[str], list[float]]:
    tesseract = shutil.which("tesseract")
    if not tesseract:
        return [], []
    process = subprocess.run(
        [
            tesseract,
            str(path),
            "stdout",
            "--psm",
            "6",
            "tsv",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if process.returncode != 0 or not process.stdout.strip():
        return [], []

    words: list[str] = []
    confidences: list[float] = []
    reader = csv.DictReader(process.stdout.splitlines(), delimiter="\t")
    for row in reader:
        text_value = (row.get("text") or "").strip()
        if not text_value:
            continue
        try:
            confidence = float(row.get("conf") or -1.0)
        except ValueError:
            confidence = -1.0
        if confidence < 0:
            continue
        words.append(text_value)
        confidences.append(confidence)
    return words, confidences


def _text_distortion_metrics(
    frame: np.ndarray,
    workdir: Path | None,
    *,
    stem: str,
) -> dict[str, Any]:
    gray = _to_gray(frame)
    text_components = _estimate_text_components(gray)
    presence = float(np.clip(text_components / 30.0, 0.0, 1.0))
    if presence < 0.18:
        return {
            "text_component_count": text_components,
            "text_presence_score": round(presence, 4),
            "ocr_status": "not_detected",
            "ocr_word_count": 0,
            "ocr_average_confidence": 0.0,
            "text_distortion_risk": 0.0,
        }

    if workdir is None:
        return {
            "text_component_count": text_components,
            "text_presence_score": round(presence, 4),
            "ocr_status": "skipped",
            "ocr_word_count": 0,
            "ocr_average_confidence": 0.0,
            "text_distortion_risk": round(0.28 * presence, 4),
        }

    temp_path = workdir / f"{stem}-ocr-frame.png"
    Image.fromarray(frame).save(temp_path)
    words, confidences = _run_tesseract(temp_path)
    if not words:
        risk = float(np.clip(0.45 + (presence * 0.4), 0.0, 1.0))
        return {
            "text_component_count": text_components,
            "text_presence_score": round(presence, 4),
            "ocr_status": "unreadable",
            "ocr_word_count": 0,
            "ocr_average_confidence": 0.0,
            "text_distortion_risk": round(risk, 4),
        }

    average_confidence = float(np.mean(confidences))
    weird_tokens = sum(
        1
        for word in words
        if sum(char.isalpha() for char in word) <= 1 and sum(char.isdigit() for char in word) <= 1
    )
    weird_ratio = weird_tokens / max(len(words), 1)
    risk = float(
        np.clip(
            (presence * np.clip((60.0 - average_confidence) / 40.0, 0.0, 1.0))
            + (weird_ratio * 0.35),
            0.0,
            1.0,
        )
    )
    return {
        "text_component_count": text_components,
        "text_presence_score": round(presence, 4),
        "ocr_status": "completed",
        "ocr_word_count": len(words),
        "ocr_average_confidence": round(average_confidence, 4),
        "text_distortion_risk": round(risk, 4),
        "ocr_preview": words[:8],
    }


def _temporal_inconsistency_score(frames: list[np.ndarray]) -> float:
    if len(frames) < 3:
        return 0.0

    downsampled = [
        cv2.resize(_to_gray(frame), (256, 256), interpolation=cv2.INTER_AREA) for frame in frames
    ]
    high_pass = [gray - cv2.GaussianBlur(gray, (0, 0), 1.0) for gray in downsampled]

    detail_diffs: list[float] = []
    global_diffs: list[float] = []
    for current, following, current_hp, following_hp in zip(
        downsampled,
        downsampled[1:],
        high_pass,
        high_pass[1:],
        strict=False,
    ):
        global_diffs.append(float(np.mean(np.abs(following - current))))
        detail_diffs.append(float(np.mean(np.abs(following_hp - current_hp))))

    detail_array = np.array(detail_diffs, dtype=np.float32)
    global_array = np.array(global_diffs, dtype=np.float32)
    instability = float(np.mean(detail_array / (global_array + 1e-6)))
    variation = float(np.std(detail_array))
    return float(
        np.clip(
            ((instability - 1.25) / 0.7) * 0.75 + ((variation - 0.01) / 0.03) * 0.25,
            0.0,
            1.0,
        )
    )


def analyze_visual_artifacts(
    path: Path,
    media_kind: MediaKind,
    *,
    workdir: Path | None = None,
) -> dict[str, float | int | str | list[str]]:
    if media_kind == MediaKind.IMAGE:
        frames = [load_image_array(path)]
    else:
        frames = sample_video_frames(path, max_frames=8)

    if not frames:
        return {
            "frame_count": 0,
            "analysis_status": "warning",
            "ai_artifact_risk": 0.5,
            "manipulation_visual_risk": 0.5,
            "temporal_inconsistency_score": 0.0,
            "summary": "No frames could be decoded for visual analysis.",
        }

    oversmoothing_scores: list[float] = []
    sharpness_ratios: list[float] = []
    texture_repeat_scores: list[float] = []
    autocorrelation_peaks: list[float] = []
    clone_scores: list[float] = []
    residual_noise_absence_scores: list[float] = []
    residual_noise_stds: list[float] = []
    noise_inconsistency_scores: list[float] = []
    banding_scores: list[float] = []
    detail_inconsistency_scores: list[float] = []

    text_candidates: list[tuple[float, dict[str, Any]]] = []

    for index, frame in enumerate(frames):
        gray = _to_gray(frame)
        sharpness_ratio, oversmoothing_score = _oversmoothing_score(gray)
        sharpness_ratios.append(sharpness_ratio)
        oversmoothing_scores.append(oversmoothing_score)

        autocorrelation_peak = _autocorrelation_peak(gray)
        autocorrelation_peaks.append(autocorrelation_peak)
        texture_repeat_scores.append(float(np.clip((autocorrelation_peak - 0.18) / 0.28, 0.0, 1.0)))

        clone_scores.append(_clone_region_score(gray))

        residual_std, noise_absence, noise_inconsistency = _residual_noise_metrics(gray)
        residual_noise_stds.append(residual_std)
        residual_noise_absence_scores.append(noise_absence)
        noise_inconsistency_scores.append(noise_inconsistency)

        banding_scores.append(_banding_score(gray))
        detail_inconsistency_scores.append(_detail_inconsistency_score(gray))

        text_metrics = _text_distortion_metrics(frame, workdir, stem=f"frame-{index}")
        text_candidates.append((float(text_metrics["text_presence_score"]), text_metrics))

    temporal_inconsistency_score = _temporal_inconsistency_score(frames)
    best_text_metrics = max(text_candidates, key=lambda item: item[0])[1]
    text_distortion_risk = float(best_text_metrics["text_distortion_risk"])

    oversmoothing_score = float(np.mean(oversmoothing_scores))
    texture_repeat_score = float(np.mean(texture_repeat_scores))
    clone_region_score = float(np.mean(clone_scores))
    residual_noise_absence_score = float(np.mean(residual_noise_absence_scores))
    residual_noise_inconsistency_score = float(np.mean(noise_inconsistency_scores))
    banding_score = float(np.mean(banding_scores))
    detail_inconsistency_score = float(np.mean(detail_inconsistency_scores))

    ai_artifact_risk = float(
        np.clip(
            (oversmoothing_score * 0.18)
            + (texture_repeat_score * 0.16)
            + (clone_region_score * 0.12)
            + (residual_noise_absence_score * 0.15)
            + (banding_score * 0.08)
            + (detail_inconsistency_score * 0.11)
            + (text_distortion_risk * 0.12)
            + (temporal_inconsistency_score * 0.08),
            0.0,
            1.0,
        )
    )
    manipulation_visual_risk = float(
        np.clip(
            (clone_region_score * 0.24)
            + (residual_noise_inconsistency_score * 0.22)
            + (detail_inconsistency_score * 0.22)
            + (text_distortion_risk * 0.12)
            + (temporal_inconsistency_score * 0.2),
            0.0,
            1.0,
        )
    )

    return {
        "frame_count": len(frames),
        "analysis_status": "completed",
        "high_frequency_ratio": round(float(np.mean(sharpness_ratios)), 4),
        "oversmoothing_score": round(oversmoothing_score, 4),
        "autocorrelation_peak": round(float(np.mean(autocorrelation_peaks)), 4),
        "texture_repeat_score": round(texture_repeat_score, 4),
        "clone_region_score": round(clone_region_score, 4),
        "residual_noise_std": round(float(np.mean(residual_noise_stds)), 5),
        "residual_noise_absence_score": round(residual_noise_absence_score, 4),
        "residual_noise_inconsistency_score": round(residual_noise_inconsistency_score, 4),
        "banding_score": round(banding_score, 4),
        "detail_inconsistency_score": round(detail_inconsistency_score, 4),
        "temporal_inconsistency_score": round(temporal_inconsistency_score, 4),
        "text_distortion_risk": round(text_distortion_risk, 4),
        "text_component_count": int(best_text_metrics["text_component_count"]),
        "text_presence_score": round(float(best_text_metrics["text_presence_score"]), 4),
        "ocr_status": str(best_text_metrics["ocr_status"]),
        "ocr_word_count": int(best_text_metrics["ocr_word_count"]),
        "ocr_average_confidence": round(float(best_text_metrics["ocr_average_confidence"]), 4),
        "ocr_preview": list(best_text_metrics.get("ocr_preview", [])),
        "ai_artifact_risk": round(ai_artifact_risk, 4),
        "manipulation_visual_risk": round(manipulation_visual_risk, 4),
        "summary": (
            "Visual analysis measured oversmoothing, texture repetition, clone-like self-similarity, "
            "noise realism, OCR text legibility, and temporal consistency."
        ),
    }
