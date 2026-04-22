from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import Settings


@lru_cache
def load_scoring_config(path: str | Path) -> dict[str, Any]:
    config_path = Path(path)
    return json.loads(config_path.read_text(encoding="utf-8"))


def get_scoring_config(settings: Settings) -> dict[str, Any]:
    return load_scoring_config(settings.scoring_config_path)
