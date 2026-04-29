from __future__ import annotations

from pathlib import Path
from uuid import uuid4
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.api.deps import ServiceContainer, get_container, get_current_user
from app.api.serializers import (
    serialize_create_session,
    serialize_results,
    serialize_session,
    serialize_status,
)
from app.models.domain import CurrentUser
from app.schemas.api import (
    AnalysisResultsResponse,
    AnalyzeMediaRequest,
    AnalyzeMediaResponse,
    CreateSessionRequest,
    CreateSessionResponse,
    HealthResponse,
    MediaKind,
    SessionResponse,
    SessionStatusResponse,
    StartSessionResponse,
    UploadSessionResponse,
)
from app.services.media.file_handling import MediaValidationError, validate_media_file
from app.services.media.file_types import resolve_media_type

router = APIRouter()


def _safe_upload_filename(filename: str | None) -> str:
    base = Path(filename or f"upload-{uuid4().hex}").name or f"upload-{uuid4().hex}"
    return "".join(char if char.isalnum() or char in {".", "-", "_"} else "_" for char in base)


@router.get("/health", response_model=HealthResponse)
async def health(
    container: Annotated[ServiceContainer, Depends(get_container)],
) -> HealthResponse:
    return HealthResponse(ok=True, environment=container.settings.app_env)


@router.post("/sessions", response_model=CreateSessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: CreateSessionRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    container: Annotated[ServiceContainer, Depends(get_container)],
) -> CreateSessionResponse:
    aggregate = await container.repository.create_session(user, payload)
    return serialize_create_session(aggregate)


@router.post(
    "/sessions/upload",
    response_model=UploadSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_session(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    container: Annotated[ServiceContainer, Depends(get_container)],
    file: Annotated[UploadFile, File(...)],
    media_kind: Annotated[str | None, Form()] = None,
) -> UploadSessionResponse:
    try:
        declared_media_kind = MediaKind(media_kind) if media_kind else None
        initial_resolution = resolve_media_type(
            filename=file.filename,
            declared_mime_type=file.content_type,
            expected_media_kind=declared_media_kind,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    upload_root = container.settings.effective_session_workdir_root / "incoming-uploads" / user.id
    upload_root.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_upload_filename(file.filename)
    destination = upload_root / f"{uuid4().hex}-{safe_name}"
    total_size = 0

    try:
        with destination.open("wb") as handle:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_size += len(chunk)
                if total_size > container.settings.max_media_size_mb * 1024 * 1024:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=(
                            "Uploaded file exceeds the configured "
                            f"{container.settings.max_media_size_mb} MB limit"
                        ),
                    )
                handle.write(chunk)

        validation = await run_in_threadpool(
            validate_media_file,
            destination,
            initial_resolution.media_kind,
            file.content_type or initial_resolution.mime_type,
            container.settings.max_media_size_mb * 1024 * 1024,
        )
        storage_bucket, storage_path, preview_storage_path = await container.storage.store_ingested_media(
            user_id=user.id,
            source_path=destination,
            extension=validation.extension,
            mime_type=validation.mime_type,
            sha256=validation.sha256,
            media_kind=validation.media_kind.value,
        )
        media_asset = await container.repository.create_or_reuse_media_asset(
            user,
            original_filename=safe_name,
            storage_bucket=storage_bucket,
            storage_path=storage_path,
            preview_storage_path=preview_storage_path,
            media_kind=validation.media_kind.value,
            mime_type=validation.mime_type,
            size_bytes=validation.size_bytes,
            sha256=validation.sha256,
            extension=validation.extension,
        )
        model_version = container.settings.forensics_model_version
        cached = await container.repository.get_cached_final_report(user, media_asset.id, model_version)
        if cached:
            return UploadSessionResponse(session=serialize_session(cached), accepted=True)

        in_flight = await container.repository.get_in_flight_report(user, media_asset.id, model_version)
        if in_flight:
            return UploadSessionResponse(session=serialize_session(in_flight), accepted=True)

        aggregate = await container.repository.create_pending_report(
            user,
            media_asset.id,
            model_version,
        )
        accepted = await container.runtime.start(
            aggregate.session.id,
            lambda: container.orchestrator.run_session(aggregate.session.id),
        )
        if not accepted:
            await container.orchestrator.run_session(aggregate.session.id)
            accepted = True
        if accepted:
            await container.repository.add_timeline_event(
                aggregate.session.id,
                "queue",
                "queued",
                "Analysis job accepted.",
                0,
            )
        latest = await container.repository.get_session(user, aggregate.session.id)
        return UploadSessionResponse(session=serialize_session(latest), accepted=accepted)
    except MediaValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
        destination.unlink(missing_ok=True)


@router.get("/sessions", response_model=list[SessionResponse])
async def list_sessions(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    container: Annotated[ServiceContainer, Depends(get_container)],
) -> list[SessionResponse]:
    sessions = await container.repository.list_sessions(user)
    return [serialize_session(item) for item in sessions]


@router.get("/sessions/{session_id}", response_model=SessionResponse)
async def get_session(
    session_id: str,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    container: Annotated[ServiceContainer, Depends(get_container)],
) -> SessionResponse:
    aggregate = await container.repository.get_session(user, session_id)
    return serialize_session(aggregate)


@router.post("/sessions/{session_id}/start", response_model=StartSessionResponse, status_code=202)
async def start_session(
    session_id: str,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    container: Annotated[ServiceContainer, Depends(get_container)],
) -> StartSessionResponse:
    aggregate = await container.repository.get_session(user, session_id)
    if aggregate.session.status.value in {"completed", "warning"} and aggregate.session.report_json:
        return StartSessionResponse(
            accepted=False,
            session_id=aggregate.session.id,
            status=aggregate.session.status,
        )
    accepted = await container.runtime.start(
        session_id, lambda: container.orchestrator.run_session(session_id)
    )
    if accepted:
        await container.repository.add_timeline_event(
            session_id,
            "queue",
            "queued",
            "Analysis job accepted.",
            0,
        )
    latest = await container.repository.get_session(user, session_id)
    return StartSessionResponse(
        accepted=accepted,
        session_id=aggregate.session.id,
        status=latest.session.status,
    )


@router.get("/sessions/{session_id}/status", response_model=SessionStatusResponse)
async def get_session_status(
    session_id: str,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    container: Annotated[ServiceContainer, Depends(get_container)],
) -> SessionStatusResponse:
    bundle = await container.repository.get_results(user, session_id)
    return serialize_status(bundle)


@router.get("/sessions/{session_id}/results", response_model=AnalysisResultsResponse)
async def get_session_results(
    session_id: str,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    container: Annotated[ServiceContainer, Depends(get_container)],
) -> AnalysisResultsResponse:
    bundle = await container.repository.get_results(user, session_id)
    return serialize_results(bundle)


@router.post("/api/analyze-media", response_model=AnalyzeMediaResponse)
async def analyze_media(
    payload: AnalyzeMediaRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    container: Annotated[ServiceContainer, Depends(get_container)],
) -> AnalyzeMediaResponse:
    media_asset = await container.repository.get_media_asset(user, payload.media_asset_id)
    model_version = container.settings.forensics_model_version

    cached = await container.repository.get_cached_final_report(user, media_asset.id, model_version)
    if cached:
        return AnalyzeMediaResponse(
            session=serialize_session(cached),
            result=cached.session.report_json,
            cached=True,
        )

    in_flight = await container.repository.get_in_flight_report(user, media_asset.id, model_version)
    if in_flight:
        return AnalyzeMediaResponse(
            session=serialize_session(in_flight),
            result=in_flight.session.report_json,
            in_flight=True,
        )

    pending = await container.repository.create_pending_report(user, media_asset.id, model_version)
    await container.orchestrator.run_session(pending.session.id)
    latest = await container.repository.get_session(user, pending.session.id)
    return AnalyzeMediaResponse(
        session=serialize_session(latest),
        result=latest.session.report_json,
    )
