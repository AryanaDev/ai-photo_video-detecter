from __future__ import annotations

import math
import struct
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    fixtures_root = repo_root / "fixtures"
    (fixtures_root / "images").mkdir(parents=True, exist_ok=True)
    (fixtures_root / "videos").mkdir(parents=True, exist_ok=True)
    (fixtures_root / "audio").mkdir(parents=True, exist_ok=True)

    camera_path = fixtures_root / "images" / "camera_like.jpg"
    replay_path = fixtures_root / "images" / "grid_replay.jpg"
    audio_path = fixtures_root / "audio" / "room_tone.wav"
    video_path = fixtures_root / "videos" / "demo_clip.mp4"

    camera = Image.new("RGB", (1280, 960), "#d9c6a3")
    draw = ImageDraw.Draw(camera)
    for y in range(960):
        color = (30 + (y % 180), 60 + (y % 120), 120 + (y % 80))
        draw.line([(0, y), (1280, y)], fill=color)
    draw.ellipse((220, 180, 980, 820), outline="#f1e7d0", width=10)
    draw.rectangle((460, 320, 820, 620), outline="#1a1a1a", width=8)
    draw.text((500, 420), "TRUST", fill="#101010")
    exif = Image.Exif()
    exif[271] = "Apple"
    exif[272] = "iPhone 15 Pro"
    exif[305] = "iOS 17.4"
    exif[306] = "2026:04:21 21:20:00"
    exif[36867] = "2026:04:21 21:18:00"
    camera.save(camera_path, exif=exif, quality=92)

    replay = Image.new("RGB", (1280, 960), "#f3f3f3")
    draw = ImageDraw.Draw(replay)
    for x in range(0, 1280, 8):
        draw.line([(x, 0), (x, 960)], fill="#767676", width=1)
    for y in range(0, 960, 8):
        draw.line([(0, y), (1280, y)], fill="#767676", width=1)
    for y in range(0, 960, 32):
        draw.line([(0, y), (1280, y)], fill="#2b6cb0", width=2)
    for x in range(0, 1280, 24):
        draw.line([(x, 0), (x, 960)], fill="#c53030", width=1)
    draw.text((80, 80), "SCREEN REPLAY", fill="#000000")
    replay.save(replay_path, quality=90)

    sample_rate = 16_000
    duration_seconds = 4.0
    with wave.open(str(audio_path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        for index in range(int(sample_rate * duration_seconds)):
            time_seconds = index / sample_rate
            if 1.2 < time_seconds < 1.8:
                amplitude = 0.0
            else:
                amplitude = 0.18 * math.sin(2 * math.pi * 220 * time_seconds)
                amplitude += 0.03 * math.sin(2 * math.pi * 330 * time_seconds)
            amplitude = max(-1.0, min(1.0, amplitude))
            wav_file.writeframes(struct.pack("<h", int(amplitude * 32767)))

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-i",
            str(camera_path),
            "-i",
            str(audio_path),
            "-t",
            "4",
            "-vf",
            "scale=1280:960",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(video_path),
        ],
        check=True,
        capture_output=True,
    )


if __name__ == "__main__":
    main()
