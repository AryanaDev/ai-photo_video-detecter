from __future__ import annotations

from abc import ABC, abstractmethod

from app.models.domain import (
    ContradictionRecord,
    CurrentUser,
    EvidenceRecord,
    LayerExecutionResult,
    ResultsBundle,
    SessionAggregate,
    TimelineRecord,
)
from app.schemas.api import CreateSessionRequest


class AnalysisRepository(ABC):
    @abstractmethod
    async def create_session(
        self, user: CurrentUser, payload: CreateSessionRequest
    ) -> SessionAggregate:
        raise NotImplementedError

    @abstractmethod
    async def list_sessions(self, user: CurrentUser) -> list[SessionAggregate]:
        raise NotImplementedError

    @abstractmethod
    async def get_session(self, user: CurrentUser, session_id: str) -> SessionAggregate:
        raise NotImplementedError

    @abstractmethod
    async def get_session_for_processing(self, session_id: str) -> SessionAggregate:
        raise NotImplementedError

    @abstractmethod
    async def update_session_state(
        self,
        session_id: str,
        *,
        status: str | None = None,
        progress_percent: int | None = None,
        verdict_label: str | None = None,
        trust_score: int | None = None,
        summary: str | None = None,
        started: bool | None = None,
        completed: bool | None = None,
        last_error: str | None = None,
        reset_decision: bool = False,
    ) -> SessionAggregate:
        raise NotImplementedError

    @abstractmethod
    async def add_timeline_event(
        self,
        session_id: str,
        stage: str,
        status: str,
        message: str,
        progress_percent: int,
    ) -> TimelineRecord:
        raise NotImplementedError

    @abstractmethod
    async def reset_session_artifacts(self, session_id: str) -> None:
        raise NotImplementedError

    @abstractmethod
    async def set_media_sha256(self, media_asset_id: str, sha256: str) -> None:
        raise NotImplementedError

    @abstractmethod
    async def save_layer_result(self, session_id: str, result: LayerExecutionResult) -> None:
        raise NotImplementedError

    @abstractmethod
    async def replace_evidence_items(
        self,
        session_id: str,
        layer_key: str,
        evidence_items: list[EvidenceRecord],
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    async def replace_contradiction_items(
        self,
        session_id: str,
        contradiction_items: list[ContradictionRecord],
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    async def get_results(self, user: CurrentUser, session_id: str) -> ResultsBundle:
        raise NotImplementedError
