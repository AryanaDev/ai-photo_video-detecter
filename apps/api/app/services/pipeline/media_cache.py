from __future__ import annotations

from typing import Any

import numpy as np

from app.models.domain import MediaKind
from app.services.visual.heuristics import load_image_array, sample_video_frames

_FRAME_CACHE_KEY = "decoded_analysis_frames"
_FRAME_CACHE_META_KEY = "decoded_analysis_frames_meta"


def get_decoded_frames(
    shared: dict[str, Any],
    *,
    media_path,
    media_kind: MediaKind,
    max_frames: int = 8,
    max_side: int = 768,
) -> list[np.ndarray]:
    cached = shared.get(_FRAME_CACHE_KEY)
    meta = shared.get(_FRAME_CACHE_META_KEY) or {}
    if (
        isinstance(cached, list)
        and meta.get("path") == str(media_path)
        and meta.get("media_kind") == media_kind.value
        and meta.get("max_frames") == max_frames
        and meta.get("max_side") == max_side
    ):
        return cached

    if media_kind == MediaKind.IMAGE:
        frames = [load_image_array(media_path, max_side=max_side)]
    else:
        frames = sample_video_frames(media_path, max_frames=max_frames, max_side=max_side)

    shared[_FRAME_CACHE_KEY] = frames
    shared[_FRAME_CACHE_META_KEY] = {
        "path": str(media_path),
        "media_kind": media_kind.value,
        "max_frames": max_frames,
        "max_side": max_side,
    }
    return frames
