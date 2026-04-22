from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.models.domain import FileValidationResult, SessionAggregate


@dataclass(slots=True)
class PipelineContext:
    session: SessionAggregate
    local_media_path: Path
    workdir: Path
    validation: FileValidationResult
    shared: dict[str, Any] = field(default_factory=dict)
