from __future__ import annotations

from copy import deepcopy
from uuid import uuid4

from fastapi import HTTPException, status

from app.models.domain import (
    ContradictionRecord,
    CurrentUser,
    EvidenceRecord,
    LayerExecutionResult,
    LayerResultRecord,
    MediaAssetRecord,
    ResultsBundle,
    SessionAggregate,
    SessionRecord,
    SessionStatus,
    TimelineRecord,
    TimelineStatus,
    VerdictLabel,
    utc_now,
)
from app.repositories.base import AnalysisRepository
from app.schemas.api import CreateSessionRequest


class InMemoryAnalysisRepository(AnalysisRepository):
    def __init__(self) -> None:
        self.media_assets: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.layer_results: dict[str, dict[str, LayerResultRecord]] = {}
        self.evidence_items: dict[str, list[EvidenceRecord]] = {}
        self.contradiction_items: dict[str, list[ContradictionRecord]] = {}
        self.timeline: dict[str, list[TimelineRecord]] = {}

    async def create_session(
        self, user: CurrentUser, payload: CreateSessionRequest
    ) -> SessionAggregate:
        now = utc_now()
        media_asset_id = str(uuid4())
        session_id = str(uuid4())
        self.media_assets[media_asset_id] = {
            "id": media_asset_id,
            "user_id": user.id,
            "original_filename": payload.original_filename,
            "storage_bucket": payload.storage_bucket,
            "storage_path": payload.storage_path,
            "media_kind": payload.media_kind,
            "mime_type": payload.mime_type,
            "size_bytes": payload.size_bytes,
            "sha256": None,
            "created_at": now,
            "updated_at": now,
        }
        self.sessions[session_id] = {
            "id": session_id,
            "user_id": user.id,
            "media_asset_id": media_asset_id,
            "status": SessionStatus.PENDING,
            "verdict_label": None,
            "trust_score": None,
            "summary": None,
            "progress_percent": 0,
            "started_at": None,
            "completed_at": None,
            "last_error": None,
            "created_at": now,
            "updated_at": now,
        }
        self.layer_results[session_id] = {}
        self.evidence_items[session_id] = []
        self.contradiction_items[session_id] = []
        self.timeline[session_id] = []
        return self._aggregate(session_id)

    async def list_sessions(self, user: CurrentUser) -> list[SessionAggregate]:
        aggregates = [
            self._aggregate(session_id)
            for session_id, raw in self.sessions.items()
            if raw["user_id"] == user.id
        ]
        return sorted(aggregates, key=lambda item: item.session.created_at, reverse=True)

    async def get_session(self, user: CurrentUser, session_id: str) -> SessionAggregate:
        aggregate = self._aggregate(session_id)
        if aggregate.session.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
        return aggregate

    async def get_session_for_processing(self, session_id: str) -> SessionAggregate:
        return self._aggregate(session_id)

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
        current = self.sessions.get(session_id)
        if not current:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
        now = utc_now()
        if status is not None:
            current["status"] = SessionStatus(status)
        if progress_percent is not None:
            current["progress_percent"] = progress_percent
        if verdict_label is not None:
            current["verdict_label"] = VerdictLabel(verdict_label)
        if trust_score is not None:
            current["trust_score"] = trust_score
        if summary is not None:
            current["summary"] = summary
        if started is True and current["started_at"] is None:
            current["started_at"] = now
        if completed is True:
            current["completed_at"] = now
        if last_error is not None:
            current["last_error"] = last_error
        if reset_decision:
            current["verdict_label"] = None
            current["trust_score"] = None
            current["summary"] = None
            current["completed_at"] = None
            current["last_error"] = None
        current["updated_at"] = now
        return self._aggregate(session_id)

    async def add_timeline_event(
        self,
        session_id: str,
        stage: str,
        status: str,
        message: str,
        progress_percent: int,
    ) -> TimelineRecord:
        if session_id not in self.sessions:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
        now = utc_now()
        timeline_item = TimelineRecord(
            id=str(uuid4()),
            session_id=session_id,
            stage=stage,
            status=TimelineStatus(status),
            message=message,
            progress_percent=progress_percent,
            started_at=now if status == TimelineStatus.RUNNING.value else None,
            completed_at=now if status != TimelineStatus.RUNNING.value else None,
        )
        self.timeline[session_id].append(timeline_item)
        return timeline_item

    async def reset_session_artifacts(self, session_id: str) -> None:
        self.layer_results[session_id] = {}
        self.evidence_items[session_id] = []
        self.contradiction_items[session_id] = []
        self.timeline[session_id] = []

    async def set_media_sha256(self, media_asset_id: str, sha256: str) -> None:
        asset = self.media_assets[media_asset_id]
        asset["sha256"] = sha256
        asset["updated_at"] = utc_now()

    async def save_layer_result(self, session_id: str, result: LayerExecutionResult) -> None:
        now = utc_now()
        existing = self.layer_results.setdefault(session_id, {}).get(result.layer_key.value)
        created_at = existing.created_at if existing else now
        self.layer_results[session_id][result.layer_key.value] = LayerResultRecord(
            id=existing.id if existing else str(uuid4()),
            session_id=session_id,
            layer_key=result.layer_key,
            status=result.status,
            summary=result.summary,
            score_contribution=round(result.score_signal * 100, 2),
            confidence=round(result.confidence, 4),
            warnings=deepcopy(result.warnings),
            details=deepcopy(result.details),
            created_at=created_at,
            updated_at=now,
        )

    async def replace_evidence_items(
        self,
        session_id: str,
        layer_key: str,
        evidence_items: list[EvidenceRecord],
    ) -> None:
        survivors = [
            item for item in self.evidence_items[session_id] if item.layer_key.value != layer_key
        ]
        self.evidence_items[session_id] = survivors + evidence_items

    async def replace_contradiction_items(
        self,
        session_id: str,
        contradiction_items: list[ContradictionRecord],
    ) -> None:
        self.contradiction_items[session_id] = contradiction_items

    async def get_results(self, user: CurrentUser, session_id: str) -> ResultsBundle:
        aggregate = await self.get_session(user, session_id)
        return ResultsBundle(
            session=aggregate,
            layer_results=sorted(
                self.layer_results[session_id].values(),
                key=lambda item: item.created_at,
            ),
            evidence_items=sorted(
                self.evidence_items[session_id],
                key=lambda item: item.created_at,
            ),
            contradiction_items=sorted(
                self.contradiction_items[session_id],
                key=lambda item: item.created_at,
            ),
            timeline=sorted(
                self.timeline[session_id],
                key=lambda item: item.completed_at or item.started_at or utc_now(),
            ),
        )

    def _aggregate(self, session_id: str) -> SessionAggregate:
        current = self.sessions.get(session_id)
        if not current:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
        media = self.media_assets[current["media_asset_id"]]
        return SessionAggregate(
            session=SessionRecord(**deepcopy(current)),
            media_asset=MediaAssetRecord(**deepcopy(media)),
        )
