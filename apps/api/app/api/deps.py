from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request

from app.core.config import Settings, get_settings
from app.models.domain import CurrentUser
from app.repositories.base import AnalysisRepository
from app.repositories.in_memory import InMemoryAnalysisRepository
from app.repositories.supabase import SupabaseAnalysisRepository
from app.services.auth import SupabaseAuthService
from app.services.observability import Observability
from app.services.pipeline.orchestrator import AnalysisOrchestrator
from app.services.runtime import SessionTaskRegistry
from app.services.scoring.config import get_scoring_config
from app.services.scoring.engine import ScoringEngine
from app.services.storage import MediaStorageService


@dataclass(slots=True)
class ServiceContainer:
    settings: Settings
    repository: AnalysisRepository
    auth_service: SupabaseAuthService
    observability: Observability
    storage: MediaStorageService
    scoring_engine: ScoringEngine
    orchestrator: AnalysisOrchestrator
    runtime: SessionTaskRegistry


def build_repository(settings: Settings) -> AnalysisRepository:
    if settings.has_supabase_service_config:
        return SupabaseAnalysisRepository(settings)
    return InMemoryAnalysisRepository()


def build_container(
    settings: Settings | None = None,
    repository: AnalysisRepository | None = None,
    runtime: SessionTaskRegistry | None = None,
) -> ServiceContainer:
    resolved_settings = settings or get_settings()
    resolved_repository = repository or build_repository(resolved_settings)
    auth_service = SupabaseAuthService(resolved_settings)
    observability = Observability(resolved_settings)
    storage = MediaStorageService(resolved_settings)
    scoring_engine = ScoringEngine(get_scoring_config(resolved_settings))
    task_runtime = runtime or SessionTaskRegistry()
    orchestrator = AnalysisOrchestrator(
        settings=resolved_settings,
        repository=resolved_repository,
        storage=storage,
        scoring_engine=scoring_engine,
        observability=observability,
    )
    return ServiceContainer(
        settings=resolved_settings,
        repository=resolved_repository,
        auth_service=auth_service,
        observability=observability,
        storage=storage,
        scoring_engine=scoring_engine,
        orchestrator=orchestrator,
        runtime=task_runtime,
    )


def get_container(request: Request) -> ServiceContainer:
    return request.app.state.container


async def get_current_user(
    container: Annotated[ServiceContainer, Depends(get_container)],
    authorization: Annotated[str | None, Header()] = None,
    x_dev_user_id: Annotated[str | None, Header()] = None,
) -> CurrentUser:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:]
    return await container.auth_service.authenticate(token, x_dev_user_id)
