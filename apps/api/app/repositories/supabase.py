from __future__ import annotations

from datetime import datetime
from typing import Any

from dateutil.parser import isoparse
from fastapi import HTTPException, status
from starlette.concurrency import run_in_threadpool
from supabase import Client, create_client

from app.core.config import Settings
from app.models.domain import (
    ContradictionRecord,
    CurrentUser,
    EvidenceRecord,
    EvidenceSignal,
    LayerExecutionResult,
    LayerKey,
    LayerResultRecord,
    LayerStatus,
    MediaAssetRecord,
    ResultsBundle,
    SessionAggregate,
    SessionRecord,
    SessionStatus,
    Severity,
    TimelineRecord,
    TimelineStatus,
    VerdictLabel,
)
from app.repositories.base import AnalysisRepository
from app.schemas.api import CreateSessionRequest


def _parse_datetime(value: str | None) -> datetime | None:
    return isoparse(value) if value else None


class SupabaseAnalysisRepository(AnalysisRepository):
    def __init__(self, settings: Settings) -> None:
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise ValueError(
                "Supabase repository requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY"
            )
        self.client: Client = create_client(
            settings.supabase_url, settings.supabase_service_role_key
        )

    async def create_session(
        self, user: CurrentUser, payload: CreateSessionRequest
    ) -> SessionAggregate:
        media_payload = {
            "user_id": user.id,
            "original_filename": payload.original_filename,
            "storage_bucket": payload.storage_bucket,
            "storage_path": payload.storage_path,
            "preview_storage_path": None,
            "media_kind": payload.media_kind.value,
            "mime_type": payload.mime_type,
            "size_bytes": payload.size_bytes,
            "extension": None,
        }
        media_row = await self._insert_single("media_assets", media_payload)
        session_row = await self._insert_single(
            "analysis_sessions",
            {
                "user_id": user.id,
                "media_asset_id": media_row["id"],
                "status": SessionStatus.PENDING.value,
                "progress_percent": 0,
            },
        )
        return self._aggregate_from_rows(session_row, media_row)

    async def list_sessions(self, user: CurrentUser) -> list[SessionAggregate]:
        sessions = await self._query_rows(
            self.client.table("analysis_sessions")
            .select("*")
            .eq("user_id", user.id)
            .order("created_at", desc=True)
        )
        if not sessions:
            return []
        media_asset_ids = [row["media_asset_id"] for row in sessions]
        media_rows = await self._query_rows(
            self.client.table("media_assets").select("*").in_("id", media_asset_ids)
        )
        media_map = {row["id"]: row for row in media_rows}
        return [
            self._aggregate_from_rows(row, media_map[row["media_asset_id"]]) for row in sessions
        ]

    async def get_session(self, user: CurrentUser, session_id: str) -> SessionAggregate:
        session_row = await self._fetch_single(
            self.client.table("analysis_sessions")
            .select("*")
            .eq("id", session_id)
            .eq("user_id", user.id)
        )
        media_row = await self._fetch_single(
            self.client.table("media_assets").select("*").eq("id", session_row["media_asset_id"])
        )
        return self._aggregate_from_rows(session_row, media_row)

    async def get_session_for_processing(self, session_id: str) -> SessionAggregate:
        session_row = await self._fetch_single(
            self.client.table("analysis_sessions").select("*").eq("id", session_id)
        )
        media_row = await self._fetch_single(
            self.client.table("media_assets").select("*").eq("id", session_row["media_asset_id"])
        )
        return self._aggregate_from_rows(session_row, media_row)

    async def get_media_asset(self, user: CurrentUser, media_asset_id: str) -> MediaAssetRecord:
        media_row = await self._fetch_single(
            self.client.table("media_assets")
            .select("*")
            .eq("id", media_asset_id)
            .eq("user_id", user.id)
        )
        return self._media_asset_from_row(media_row)

    async def get_media_asset_by_sha256(
        self, user: CurrentUser, sha256: str
    ) -> MediaAssetRecord | None:
        response = await self._query_rows(
            self.client.table("media_assets")
            .select("*")
            .eq("user_id", user.id)
            .eq("sha256", sha256)
            .limit(1)
        )
        if not response:
            return None
        return self._media_asset_from_row(response[0])

    async def create_or_reuse_media_asset(
        self,
        user: CurrentUser,
        *,
        original_filename: str,
        storage_bucket: str,
        storage_path: str,
        preview_storage_path: str | None,
        media_kind: str,
        mime_type: str,
        size_bytes: int,
        sha256: str,
        extension: str,
    ) -> MediaAssetRecord:
        existing = await self.get_media_asset_by_sha256(user, sha256)
        payload = {
            "user_id": user.id,
            "original_filename": original_filename,
            "storage_bucket": storage_bucket,
            "storage_path": storage_path,
            "preview_storage_path": preview_storage_path,
            "media_kind": media_kind,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            "sha256": sha256,
            "extension": extension,
        }
        if existing:
            await self._update_rows(
                self.client.table("media_assets").update(payload).eq("id", existing.id)
            )
            media_row = await self._fetch_single(
                self.client.table("media_assets").select("*").eq("id", existing.id)
            )
            return self._media_asset_from_row(media_row)

        media_row = await self._insert_single("media_assets", payload)
        return self._media_asset_from_row(media_row)

    async def get_cached_final_report(
        self,
        user: CurrentUser,
        media_asset_id: str,
        model_version: str,
    ) -> SessionAggregate | None:
        rows = await self._query_rows(
            self.client.table("analysis_sessions")
            .select("*")
            .eq("user_id", user.id)
            .eq("media_asset_id", media_asset_id)
            .eq("model_version", model_version)
            .in_("status", [SessionStatus.COMPLETED.value, SessionStatus.WARNING.value])
            .order("updated_at", desc=True)
            .limit(5)
        )
        rows = [row for row in rows if row.get("report_json")]
        if not rows:
            return None
        media_row = await self._fetch_single(
            self.client.table("media_assets").select("*").eq("id", media_asset_id)
        )
        return self._aggregate_from_rows(rows[0], media_row)

    async def get_in_flight_report(
        self,
        user: CurrentUser,
        media_asset_id: str,
        model_version: str,
    ) -> SessionAggregate | None:
        rows = await self._query_rows(
            self.client.table("analysis_sessions")
            .select("*")
            .eq("user_id", user.id)
            .eq("media_asset_id", media_asset_id)
            .eq("model_version", model_version)
            .in_(
                "status",
                [
                    SessionStatus.PENDING.value,
                    SessionStatus.READY.value,
                    SessionStatus.RUNNING.value,
                ],
            )
            .order("updated_at", desc=True)
            .limit(1)
        )
        if not rows:
            return None
        media_row = await self._fetch_single(
            self.client.table("media_assets").select("*").eq("id", media_asset_id)
        )
        return self._aggregate_from_rows(rows[0], media_row)

    async def create_pending_report(
        self,
        user: CurrentUser,
        media_asset_id: str,
        model_version: str,
    ) -> SessionAggregate:
        session_row = await self._insert_single(
            "analysis_sessions",
            {
                "user_id": user.id,
                "media_asset_id": media_asset_id,
                "status": SessionStatus.PENDING.value,
                "progress_percent": 0,
                "model_version": model_version,
            },
        )
        media_row = await self._fetch_single(
            self.client.table("media_assets").select("*").eq("id", media_asset_id)
        )
        return self._aggregate_from_rows(session_row, media_row)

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
        report_json: dict | None = None,
        reset_decision: bool = False,
    ) -> SessionAggregate:
        patch: dict[str, Any] = {}
        if status is not None:
            patch["status"] = status
        if progress_percent is not None:
            patch["progress_percent"] = progress_percent
        if verdict_label is not None:
            patch["verdict_label"] = verdict_label
        if trust_score is not None:
            patch["trust_score"] = trust_score
        if summary is not None:
            patch["summary"] = summary
        if started is True:
            patch["started_at"] = datetime.utcnow().isoformat()
        if completed is True:
            patch["completed_at"] = datetime.utcnow().isoformat()
        if last_error is not None:
            patch["last_error"] = last_error
        if report_json is not None:
            patch["report_json"] = report_json
        if reset_decision:
            patch["verdict_label"] = None
            patch["trust_score"] = None
            patch["summary"] = None
            patch["completed_at"] = None
            patch["last_error"] = None
            patch["report_json"] = None
        await self._update_rows(
            self.client.table("analysis_sessions").update(patch).eq("id", session_id)
        )
        session_row = await self._fetch_single(
            self.client.table("analysis_sessions").select("*").eq("id", session_id)
        )
        media_row = await self._fetch_single(
            self.client.table("media_assets").select("*").eq("id", session_row["media_asset_id"])
        )
        return self._aggregate_from_rows(session_row, media_row)

    async def add_timeline_event(
        self,
        session_id: str,
        stage: str,
        status: str,
        message: str,
        progress_percent: int,
    ) -> TimelineRecord:
        aggregate = await self.get_session_for_processing(session_id)
        now = datetime.utcnow().isoformat()
        payload = {
            "session_id": session_id,
            "user_id": aggregate.session.user_id,
            "stage": stage,
            "status": status,
            "message": message,
            "progress_percent": progress_percent,
            "started_at": now if status == TimelineStatus.RUNNING.value else None,
            "completed_at": now if status != TimelineStatus.RUNNING.value else None,
        }
        row = await self._insert_single("processing_jobs", payload)
        return self._timeline_from_row(row)

    async def reset_session_artifacts(self, session_id: str) -> None:
        await self._delete_rows(
            self.client.table("layer_results").delete().eq("session_id", session_id)
        )
        await self._delete_rows(
            self.client.table("evidence_items").delete().eq("session_id", session_id)
        )
        await self._delete_rows(
            self.client.table("contradiction_items").delete().eq("session_id", session_id)
        )
        await self._delete_rows(
            self.client.table("processing_jobs").delete().eq("session_id", session_id)
        )

    async def set_media_sha256(self, media_asset_id: str, sha256: str) -> None:
        await self._update_rows(
            self.client.table("media_assets").update({"sha256": sha256}).eq("id", media_asset_id)
        )

    async def save_layer_result(self, session_id: str, result: LayerExecutionResult) -> None:
        aggregate = await self.get_session_for_processing(session_id)
        payload = {
            "session_id": session_id,
            "user_id": aggregate.session.user_id,
            "layer_key": result.layer_key.value,
            "status": result.status.value,
            "summary": result.summary,
            "score_contribution": round(result.score_signal * 100, 2),
            "confidence": round(result.confidence, 4),
            "warnings": result.warnings,
            "details": result.details,
        }
        await self._upsert_rows(
            self.client.table("layer_results").upsert(payload, on_conflict="session_id,layer_key")
        )

    async def replace_evidence_items(
        self,
        session_id: str,
        layer_key: str,
        evidence_items: list[EvidenceRecord],
    ) -> None:
        await self._delete_rows(
            self.client.table("evidence_items")
            .delete()
            .eq("session_id", session_id)
            .eq("layer_key", layer_key)
        )
        if not evidence_items:
            return
        aggregate = await self.get_session_for_processing(session_id)
        rows = [
            {
                "id": item.id,
                "session_id": item.session_id,
                "user_id": aggregate.session.user_id,
                "layer_key": item.layer_key.value,
                "title": item.title,
                "detail": item.detail,
                "severity": item.severity.value,
                "signal": item.signal.value,
                "metric_value": item.metric_value,
            }
            for item in evidence_items
        ]
        await self._insert_many("evidence_items", rows)

    async def replace_contradiction_items(
        self,
        session_id: str,
        contradiction_items: list[ContradictionRecord],
    ) -> None:
        await self._delete_rows(
            self.client.table("contradiction_items").delete().eq("session_id", session_id)
        )
        if not contradiction_items:
            return
        aggregate = await self.get_session_for_processing(session_id)
        rows = [
            {
                "id": item.id,
                "session_id": item.session_id,
                "user_id": aggregate.session.user_id,
                "title": item.title,
                "detail": item.detail,
                "severity": item.severity.value,
                "impacted_layers": [layer.value for layer in item.impacted_layers],
            }
            for item in contradiction_items
        ]
        await self._insert_many("contradiction_items", rows)

    async def get_results(self, user: CurrentUser, session_id: str) -> ResultsBundle:
        aggregate = await self.get_session(user, session_id)
        layers = await self._query_rows(
            self.client.table("layer_results")
            .select("*")
            .eq("session_id", session_id)
            .order("created_at")
        )
        evidence = await self._query_rows(
            self.client.table("evidence_items")
            .select("*")
            .eq("session_id", session_id)
            .order("created_at")
        )
        contradictions = await self._query_rows(
            self.client.table("contradiction_items")
            .select("*")
            .eq("session_id", session_id)
            .order("created_at")
        )
        timeline = await self._query_rows(
            self.client.table("processing_jobs")
            .select("*")
            .eq("session_id", session_id)
            .order("created_at")
        )
        return ResultsBundle(
            session=aggregate,
            layer_results=[self._layer_result_from_row(row) for row in layers],
            evidence_items=[self._evidence_from_row(row) for row in evidence],
            contradiction_items=[self._contradiction_from_row(row) for row in contradictions],
            timeline=[self._timeline_from_row(row) for row in timeline],
        )

    async def _insert_single(self, table_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = await run_in_threadpool(self.client.table(table_name).insert(payload).execute)
        return response.data[0]

    async def _insert_many(
        self, table_name: str, rows: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        response = await run_in_threadpool(self.client.table(table_name).insert(rows).execute)
        return response.data

    async def _fetch_single(self, query) -> dict[str, Any]:
        response = await run_in_threadpool(query.limit(1).execute)
        if not response.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Record not found")
        return response.data[0]

    async def _query_rows(self, query) -> list[dict[str, Any]]:
        response = await run_in_threadpool(query.execute)
        return response.data

    async def _update_rows(self, query) -> list[dict[str, Any]]:
        response = await run_in_threadpool(query.execute)
        return response.data

    async def _delete_rows(self, query) -> list[dict[str, Any]]:
        response = await run_in_threadpool(query.execute)
        return response.data

    async def _upsert_rows(self, query) -> list[dict[str, Any]]:
        response = await run_in_threadpool(query.execute)
        return response.data

    def _aggregate_from_rows(
        self, session_row: dict[str, Any], media_row: dict[str, Any]
    ) -> SessionAggregate:
        return SessionAggregate(
            session=self._session_from_row(session_row),
            media_asset=self._media_asset_from_row(media_row),
        )

    def _session_from_row(self, row: dict[str, Any]) -> SessionRecord:
        return SessionRecord(
            id=row["id"],
            user_id=row["user_id"],
            media_asset_id=row["media_asset_id"],
            status=SessionStatus(row["status"]),
            verdict_label=VerdictLabel(row["verdict_label"]) if row.get("verdict_label") else None,
            trust_score=row.get("trust_score"),
            summary=row.get("summary"),
            progress_percent=row.get("progress_percent", 0),
            started_at=_parse_datetime(row.get("started_at")),
            completed_at=_parse_datetime(row.get("completed_at")),
            last_error=row.get("last_error"),
            created_at=isoparse(row["created_at"]),
            updated_at=isoparse(row["updated_at"]),
            model_version=row.get("model_version"),
            report_json=row.get("report_json"),
        )

    def _media_asset_from_row(self, row: dict[str, Any]) -> MediaAssetRecord:
        from app.models.domain import MediaKind

        return MediaAssetRecord(
            id=row["id"],
            user_id=row["user_id"],
            original_filename=row["original_filename"],
            storage_bucket=row["storage_bucket"],
            storage_path=row["storage_path"],
            media_kind=MediaKind(row["media_kind"]),
            mime_type=row["mime_type"],
            size_bytes=row["size_bytes"],
            sha256=row.get("sha256"),
            created_at=isoparse(row["created_at"]),
            updated_at=isoparse(row["updated_at"]),
            preview_storage_path=row.get("preview_storage_path"),
            extension=row.get("extension"),
        )

    def _layer_result_from_row(self, row: dict[str, Any]) -> LayerResultRecord:
        return LayerResultRecord(
            id=row["id"],
            session_id=row["session_id"],
            layer_key=LayerKey(row["layer_key"]),
            status=LayerStatus(row["status"]),
            summary=row["summary"],
            score_contribution=float(row["score_contribution"]),
            confidence=float(row["confidence"]),
            warnings=row.get("warnings") or [],
            details=row.get("details") or {},
            created_at=isoparse(row["created_at"]),
            updated_at=isoparse(row["updated_at"]),
        )

    def _evidence_from_row(self, row: dict[str, Any]) -> EvidenceRecord:
        return EvidenceRecord(
            id=row["id"],
            session_id=row["session_id"],
            layer_key=LayerKey(row["layer_key"]),
            title=row["title"],
            detail=row["detail"],
            severity=Severity(row["severity"]),
            signal=EvidenceSignal(row["signal"]),
            metric_value=float(row["metric_value"])
            if row.get("metric_value") is not None
            else None,
            created_at=isoparse(row["created_at"]),
        )

    def _contradiction_from_row(self, row: dict[str, Any]) -> ContradictionRecord:
        return ContradictionRecord(
            id=row["id"],
            session_id=row["session_id"],
            title=row["title"],
            detail=row["detail"],
            severity=Severity(row["severity"]),
            impacted_layers=[LayerKey(item) for item in row.get("impacted_layers") or []],
            created_at=isoparse(row["created_at"]),
        )

    def _timeline_from_row(self, row: dict[str, Any]) -> TimelineRecord:
        return TimelineRecord(
            id=row["id"],
            session_id=row["session_id"],
            stage=row["stage"],
            status=TimelineStatus(row["status"]),
            message=row["message"],
            progress_percent=int(row["progress_percent"]),
            started_at=_parse_datetime(row.get("started_at")),
            completed_at=_parse_datetime(row.get("completed_at")),
        )
