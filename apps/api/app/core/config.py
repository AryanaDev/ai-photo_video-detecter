from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def is_placeholder_value(value: str | None) -> bool:
    if value is None:
        return True
    normalized = value.strip().lower()
    if not normalized:
        return True
    placeholder_fragments = (
        "your-project-id",
        "your-supabase",
        "your-lan-ip",
        "example.supabase.co",
        "your-supabase-anon-key",
        "your-supabase-service-role-key",
    )
    return any(fragment in normalized for fragment in placeholder_fragments)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    api_allow_dev_auth_bypass: bool = Field(default=False, alias="API_ALLOW_DEV_AUTH_BYPASS")
    supabase_url: str | None = Field(default=None, alias="SUPABASE_URL")
    supabase_anon_key: str | None = Field(default=None, alias="SUPABASE_ANON_KEY")
    supabase_service_role_key: str | None = Field(default=None, alias="SUPABASE_SERVICE_ROLE_KEY")
    supabase_storage_bucket: str = Field(default="media-uploads", alias="SUPABASE_STORAGE_BUCKET")
    max_media_size_mb: int = Field(default=150, alias="MAX_MEDIA_SIZE_MB")
    session_workdir_root: Path | None = Field(default=None, alias="SESSION_WORKDIR_ROOT")
    forensics_model_version: str = Field(default="forensics-v3", alias="FORENSICS_MODEL_VERSION")
    sentry_dsn: str | None = Field(default=None, alias="SENTRY_DSN")
    posthog_api_key: str | None = Field(default=None, alias="POSTHOG_API_KEY")
    posthog_host: str | None = Field(default=None, alias="POSTHOG_HOST")

    @property
    def repo_root(self) -> Path:
        return Path(__file__).resolve().parents[4]

    @property
    def scoring_config_path(self) -> Path:
        return self.repo_root / "packages" / "scoring" / "src" / "weights.json"

    @property
    def effective_session_workdir_root(self) -> Path:
        if self.session_workdir_root:
            return Path(self.session_workdir_root).resolve()
        return self.repo_root / "apps" / "api" / ".session-workdir"

    @property
    def local_media_upload_root(self) -> Path:
        return self.effective_session_workdir_root.parent / ".local-media-uploads"

    @property
    def has_supabase_auth_config(self) -> bool:
        return not is_placeholder_value(self.supabase_url) and not is_placeholder_value(
            self.supabase_anon_key
        )

    @property
    def has_supabase_service_config(self) -> bool:
        return not is_placeholder_value(self.supabase_url) and not is_placeholder_value(
            self.supabase_service_role_key
        )


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.effective_session_workdir_root.mkdir(parents=True, exist_ok=True)
    return settings
