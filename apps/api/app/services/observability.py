from __future__ import annotations

import logging
from typing import Any

from app.core.config import Settings

logger = logging.getLogger(__name__)


class Observability:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def capture_exception(self, error: Exception, *, extra: dict[str, Any] | None = None) -> None:
        if self.settings.sentry_dsn:
            logger.error("Sentry hook not wired in this MVP build; error=%s extra=%s", error, extra)
            return
        logger.warning("Captured exception: %s extra=%s", error, extra)

    def track(self, event: str, properties: dict[str, Any] | None = None) -> None:
        if self.settings.posthog_api_key and self.settings.posthog_host:
            logger.info(
                "Analytics hook disabled in code path for event=%s properties=%s", event, properties
            )
