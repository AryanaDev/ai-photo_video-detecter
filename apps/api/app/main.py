from __future__ import annotations

from fastapi import FastAPI

from app.api.deps import ServiceContainer, build_container
from app.api.routes import router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.repositories.base import AnalysisRepository
from app.services.runtime import SessionTaskRegistry


def create_app(
    settings: Settings | None = None,
    repository: AnalysisRepository | None = None,
    runtime: SessionTaskRegistry | None = None,
) -> FastAPI:
    configure_logging()
    app = FastAPI(title="Forensic Trust API", version="0.1.0")
    app.include_router(router)
    container: ServiceContainer = build_container(
        settings=settings or get_settings(),
        repository=repository,
        runtime=runtime,
    )
    app.state.container = container
    return app


app = create_app()
