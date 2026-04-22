from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app
from app.repositories.in_memory import InMemoryAnalysisRepository


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings.model_validate(
        {
            "APP_ENV": "test",
            "API_ALLOW_DEV_AUTH_BYPASS": True,
            "SESSION_WORKDIR_ROOT": str(tmp_path / "session-workdirs"),
        }
    )


@pytest.fixture
def repository() -> InMemoryAnalysisRepository:
    return InMemoryAnalysisRepository()


@pytest.fixture
async def async_client(test_settings: Settings, repository: InMemoryAnalysisRepository):
    app = create_app(settings=test_settings, repository=repository)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        yield client


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"x-dev-user-id": "user-123"}


@pytest.fixture
def fixture_root() -> Path:
    return Path(__file__).resolve().parents[3] / "fixtures"
