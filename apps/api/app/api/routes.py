from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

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
    CreateSessionRequest,
    CreateSessionResponse,
    HealthResponse,
    SessionResponse,
    SessionStatusResponse,
    StartSessionResponse,
)

router = APIRouter()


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
