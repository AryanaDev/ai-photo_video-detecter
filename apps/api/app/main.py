from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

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
    resolved_settings = settings or get_settings()
    app = FastAPI(title="Forensic Trust API", version="0.1.0")
    if resolved_settings.app_env != "production":
        # Expo web runs from a separate local origin than the API.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.include_router(router)
    container: ServiceContainer = build_container(
        settings=resolved_settings,
        repository=repository,
        runtime=runtime,
    )
    app.state.container = container
    return app


app = create_app()
