from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import librosa
import numpy as np

from app.services.media.probe import find_ffmpeg_executable


def analyze_audio_continuity(media_path: Path, workdir: Path) -> dict[str, Any]:
    ffmpeg = find_ffmpeg_executable()
    if not ffmpeg:
        return {"status": "unsupported", "summary": "FFmpeg is unavailable for audio extraction."}

    extracted = workdir / "audio-track.wav"
    process = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(media_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(extracted),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    combined_output = f"{process.stdout}\n{process.stderr}"
    if "Audio:" not in combined_output:
        return {"status": "not_applicable", "summary": "No audio track detected in uploaded media."}
    if process.returncode != 0 or not extracted.exists():
        return {
            "status": "warning",
            "summary": "Audio extraction failed; continuity checks were skipped.",
            "warning": combined_output.strip()[-500:],
        }

    signal, sample_rate = librosa.load(extracted, sr=16000, mono=True)
    if signal.size == 0:
        return {"status": "warning", "summary": "Extracted audio was empty after decoding."}

    rms = librosa.feature.rms(y=signal)[0]
    silence_threshold = max(float(rms.max()) * 0.08, 1e-4)
    silence_ratio = float(np.mean(rms < silence_threshold))
    rms_jump_ratio = float(np.mean(np.abs(np.diff(rms)) > max(float(np.std(rms)) * 2.5, 0.02)))

    mfcc = librosa.feature.mfcc(y=signal, sr=sample_rate, n_mfcc=13).T
    if mfcc.shape[0] > 1:
        mfcc_deltas = np.linalg.norm(np.diff(mfcc, axis=0), axis=1)
        splice_risk = float(np.clip(np.percentile(mfcc_deltas, 95) / 60.0, 0.0, 1.0))
    else:
        splice_risk = 0.0

    flatness = librosa.feature.spectral_flatness(y=signal)[0]
    quiet_mask = rms < silence_threshold
    if quiet_mask.any():
        room_tone_score = float(np.clip(np.std(flatness[quiet_mask]) / 0.2, 0.0, 1.0))
    else:
        room_tone_score = 0.0

    continuity_risk = float(
        np.clip(
            np.mean([min(silence_ratio, 1.0), rms_jump_ratio, splice_risk, room_tone_score]),
            0.0,
            1.0,
        )
    )

    return {
        "status": "completed",
        "summary": "Audio continuity heuristics completed.",
        "duration_seconds": round(signal.shape[0] / sample_rate, 3),
        "silence_ratio": round(silence_ratio, 4),
        "splice_risk": round(splice_risk, 4),
        "room_tone_score": round(room_tone_score, 4),
        "rms_jump_ratio": round(rms_jump_ratio, 4),
        "continuity_risk": round(continuity_risk, 4),
    }
