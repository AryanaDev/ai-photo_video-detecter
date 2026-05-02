from __future__ import annotations

from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.models.domain import (
    ContradictionRecord,
    EvidenceRecord,
    EvidenceSignal,
    LayerExecutionResult,
    LayerKey,
    LayerStatus,
    SessionStatus,
    Severity,
)
from app.repositories.base import AnalysisRepository
from app.services.media.file_handling import (
    MediaValidationError,
    build_session_workspace,
    cleanup_session_workspace,
    validate_media_file,
)
from app.services.observability import Observability
from app.services.pipeline.layers.audio import run_audio_layer
from app.services.pipeline.layers.metadata import run_metadata_layer
from app.services.pipeline.layers.physics import run_physics_layer
from app.services.pipeline.layers.provenance import run_provenance_layer
from app.services.pipeline.layers.scoring import run_scoring_layer
from app.services.pipeline.layers.visual import run_visual_layer
from app.services.pipeline.types import PipelineContext
from app.services.scoring.engine import ScoringEngine
from app.services.storage import MediaStorageService


class AnalysisOrchestrator:
    def __init__(
        self,
        settings: Settings,
        repository: AnalysisRepository,
        storage: MediaStorageService,
        scoring_engine: ScoringEngine,
        observability: Observability,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.storage = storage
        self.scoring_engine = scoring_engine
        self.observability = observability

    async def run_session(self, session_id: str) -> None:
        session = await self.repository.get_session_for_processing(session_id)
        workdir = build_session_workspace(self.settings.effective_session_workdir_root, session_id)

        try:
            await self.repository.reset_session_artifacts(session_id)
            await self.repository.update_session_state(
                session_id,
                status=SessionStatus.RUNNING.value,
                progress_percent=2,
                started=True,
                last_error="",
                reset_decision=True,
            )
            await self.repository.add_timeline_event(
                session_id,
                "download",
                "running",
                "Downloading media from storage.",
                5,
            )

            destination = workdir / self._safe_filename(session.media_asset.original_filename)
            local_media_path = await self.storage.download(session.media_asset, destination)
            validation = await run_in_threadpool(
                validate_media_file,
                local_media_path,
                session.media_asset.media_kind,
                session.media_asset.mime_type,
                self.settings.max_media_size_mb * 1024 * 1024,
            )
            await self.repository.set_media_sha256(session.media_asset.id, validation.sha256)
            await self.repository.update_session_state(session_id, progress_percent=10)
            await self.repository.add_timeline_event(
                session_id,
                "download",
                "completed",
                "Media downloaded, validated, and hashed.",
                10,
            )

            context = PipelineContext(
                session=session,
                local_media_path=local_media_path,
                workdir=workdir,
                validation=validation,
            )
            layer_results: list[LayerExecutionResult] = []
            layer_plan = [
                ("l1_metadata", 22, run_metadata_layer),
                ("l4_provenance", 34, run_provenance_layer),
                ("l2_visual", 54, run_visual_layer),
                ("l3_physics", 72, run_physics_layer),
                ("l5_audio", 88, run_audio_layer),
            ]
            layer_runtime_ms: dict[str, int] = {}
            cached_layers: list[str] = []

            for stage_name, progress, runner in layer_plan:
                await self.repository.add_timeline_event(
                    session_id,
                    stage_name,
                    "running",
                    f"Executing {stage_name}.",
                    max(progress - 10, 10),
                )
                started_at = perf_counter()
                result = await self._run_layer(runner, context, LayerKey(stage_name))
                runtime_ms = int(round((perf_counter() - started_at) * 1000))
                result.details = {
                    **result.details,
                    "runtime_ms": runtime_ms,
                    "cache_hit": bool(result.details.get("cache_hit")),
                }
                layer_runtime_ms[result.layer_key.value] = runtime_ms
                if result.details["cache_hit"]:
                    cached_layers.append(result.layer_key.value)
                layer_results.append(result)
                await self.repository.save_layer_result(session_id, result)
                await self.repository.replace_evidence_items(
                    session_id,
                    result.layer_key.value,
                    self._build_evidence_records(session_id, result),
                )
                await self.repository.update_session_state(session_id, progress_percent=progress)
                await self.repository.add_timeline_event(
                    session_id,
                    stage_name,
                    self._timeline_status_for(result.status),
                    result.summary,
                    progress,
                )

            scoring_started_at = perf_counter()
            scoring_layer = run_scoring_layer(self.scoring_engine, layer_results)
            scoring_runtime_ms = int(round((perf_counter() - scoring_started_at) * 1000))
            scoring_layer.details = {
                **scoring_layer.details,
                "runtime_ms": scoring_runtime_ms,
                "cache_hit": False,
            }
            layer_runtime_ms[LayerKey.L6_SCORING.value] = scoring_runtime_ms
            report_json = scoring_layer.details.get("report_json")
            if isinstance(report_json, dict):
                slowest_layer = max(layer_runtime_ms.items(), key=lambda item: item[1], default=(None, 0))[0]
                report_json["performance"] = {
                    "layer_runtime_ms": layer_runtime_ms,
                    "slowest_layer": slowest_layer,
                    "cached_layers": cached_layers,
                    "layer_order": [item[0] for item in layer_plan] + [LayerKey.L6_SCORING.value],
                    "safe_next_optimizations": [
                        "Move heavy visual OCR/text checks into a background worker.",
                        "Promote frequency/noise heuristics into vectorized Python/NumPy kernels.",
                        "Cache decoded video frame samples across temporal and physics layers.",
                    ],
                    "python_worker_candidates": [
                        "visual_ensemble",
                        "frequency_noise_detector",
                        "video_temporal_hooks",
                    ],
                    "forensic_source": "original_media_asset",
                }
                scoring_layer.details["report_json"] = report_json
            await self.repository.save_layer_result(session_id, scoring_layer)
            contradiction_records = self._build_contradiction_records(
                session_id,
                scoring_layer.candidate_contradictions,
            )
            await self.repository.replace_contradiction_items(session_id, contradiction_records)

            final_status = (
                SessionStatus.WARNING.value
                if any(result.status in {LayerStatus.WARNING, LayerStatus.FAILED} for result in layer_results)
                else SessionStatus.COMPLETED.value
            )
            trust_score = int(scoring_layer.details["trust_score"])
            verdict_label = str(scoring_layer.details["verdict_label"])
            report_json = scoring_layer.details.get("report_json")
            await self.repository.update_session_state(
                session_id,
                status=final_status,
                progress_percent=100,
                verdict_label=verdict_label,
                trust_score=trust_score,
                summary=scoring_layer.summary,
                completed=True,
                report_json=report_json if isinstance(report_json, dict) else None,
            )
            await self.repository.add_timeline_event(
                session_id,
                "l6_scoring",
                "completed",
                scoring_layer.summary,
                100,
            )
        except MediaValidationError as exc:
            await self._fail_session(session_id, f"Media validation failed: {exc}")
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
            await self._fail_session(
                session_id,
                f"Pipeline dependency failed with HTTP {exc.status_code}: {detail}",
            )
        except Exception as exc:  # noqa: BLE001
            self.observability.capture_exception(exc, extra={"session_id": session_id})
            await self._fail_session(session_id, f"Analysis pipeline failed: {exc}")
        finally:
            cleanup_session_workspace(workdir)

    async def _run_layer(
        self,
        runner,
        context: PipelineContext,
        fallback_layer_key: LayerKey,
    ) -> LayerExecutionResult:
        try:
            return await run_in_threadpool(runner, context)
        except Exception as exc:  # noqa: BLE001
            self.observability.capture_exception(exc, extra={"layer": fallback_layer_key.value})
            return LayerExecutionResult(
                layer_key=fallback_layer_key,
                status=LayerStatus.FAILED,
                summary=f"{fallback_layer_key.value} failed with a recoverable error.",
                score_signal=0.5,
                confidence=0.2,
                warnings=[str(exc)],
                details={"error": str(exc)},
            )

    async def _fail_session(self, session_id: str, reason: str) -> None:
        await self.repository.update_session_state(
            session_id,
            status=SessionStatus.FAILED.value,
            progress_percent=100,
            summary=reason,
            completed=True,
            last_error=reason,
        )
        await self.repository.add_timeline_event(session_id, "pipeline", "failed", reason, 100)

    def _timeline_status_for(self, layer_status: LayerStatus) -> str:
        mapping = {
            LayerStatus.COMPLETED: "completed",
            LayerStatus.WARNING: "warning",
            LayerStatus.FAILED: "failed",
            LayerStatus.UNSUPPORTED: "warning",
            LayerStatus.NOT_APPLICABLE: "completed",
        }
        return mapping.get(layer_status, "warning")

    def _build_evidence_records(
        self,
        session_id: str,
        result: LayerExecutionResult,
    ) -> list[EvidenceRecord]:
        from app.models.domain import utc_now

        now = utc_now()
        return [
            EvidenceRecord(
                id=str(uuid4()),
                session_id=session_id,
                layer_key=result.layer_key,
                title=item.title,
                detail=item.detail,
                severity=Severity(item.severity.value),
                signal=EvidenceSignal(item.signal.value),
                metric_value=item.metric_value,
                created_at=now,
            )
            for item in result.evidence_items
        ]

    def _build_contradiction_records(
        self,
        session_id: str,
        contradictions,
    ) -> list[ContradictionRecord]:
        from app.models.domain import utc_now

        now = utc_now()
        return [
            ContradictionRecord(
                id=str(uuid4()),
                session_id=session_id,
                title=item.title,
                detail=item.detail,
                severity=item.severity,
                impacted_layers=item.impacted_layers,
                created_at=now,
            )
            for item in contradictions
        ]

    def _safe_filename(self, filename: str) -> str:
        base = Path(filename).name or "upload.bin"
        return "".join(char if char.isalnum() or char in {".", "-", "_"} else "_" for char in base)
