"""Ends the anonymous conversations left idle (core/agent/anonymous.py), and at the daemon's start deletes what one cut
short left behind. Ticks read the wall clock, so one idle while the computer slept or the daemon was down goes within a
tick."""

import asyncio
import contextlib
from datetime import UTC, datetime

from lo9i.core.agent import AssistantService
from lo9i.core.config import settings

_TICK_SECONDS = 60


class AnonymousConversations:
    name = "anonymous conversations"

    def __init__(self, service: AssistantService) -> None:
        self._service = service
        self._swept = False

    async def run(self, stop: asyncio.Event) -> None:
        if not self._swept:
            await self._service.end_unlisted_anonymous(settings.owner_id)
            self._swept = True
        while not stop.is_set():
            await self._service.end_idle_anonymous(settings.owner_id, datetime.now(UTC))
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=_TICK_SECONDS)
