from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)


class SessionTaskRegistry:
    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._lock = asyncio.Lock()

    async def start(self, session_id: str, runner: Callable[[], Awaitable[None]]) -> bool:
        async with self._lock:
            existing = self._tasks.get(session_id)
            if existing and not existing.done():
                return False
            task = asyncio.create_task(self._wrap(session_id, runner))
            self._tasks[session_id] = task
            return True

    async def _wrap(self, session_id: str, runner: Callable[[], Awaitable[None]]) -> None:
        try:
            await runner()
        except Exception:  # noqa: BLE001
            logger.exception("Background session task crashed", extra={"session_id": session_id})
        finally:
            async with self._lock:
                self._tasks.pop(session_id, None)

    async def is_running(self, session_id: str) -> bool:
        async with self._lock:
            task = self._tasks.get(session_id)
            return task is not None and not task.done()
