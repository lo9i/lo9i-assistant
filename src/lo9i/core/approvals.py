"""Approvals for runs nobody is watching (scheduled jobs), answered on a channel the user carries.

A channel adapter registers a forwarder while it can deliver (Telegram), like the outbox. A job
run that needs approval pauses; the scheduler asks here, the forwarder shows the request with
Approve and Reject buttons, and the adapter passes the answer back with `answer`. With no
forwarder registered, unattended runs deny instead (`tools/approval.py`).

A subagent working in the background (core/background_subagents/) waits here too, with no time limit: for the apps,
which answer through `answer`, and for the chat channel its conversation is on, which gets the request.

Where a request is forwarded, how it's answered and one nobody answered go into the approvals' record
(core/approval_log/), which the request itself is recorded in by whoever asks.
"""

import asyncio
import contextlib
import logging
from collections.abc import Collection
from typing import Any, Protocol

from lo9i.core.approval_log.log import ApprovalLog
from lo9i.core.outbox import DeliveryError

logger = logging.getLogger(__name__)

Decision = dict[str, Any]


class Forwarder(Protocol):
    async def forward(self, interrupt_id: str, title: str, request: dict[str, Any]) -> None:
        """Show the request to the user with buttons that answer it. Raises DeliveryError."""
        ...


class RemoteApprovals:
    def __init__(self, log: ApprovalLog | None = None) -> None:
        self._log = log
        self._forwarders: dict[str, Forwarder] = {}
        self._waiting: dict[str, asyncio.Future[Decision]] = {}
        self._available = asyncio.Event()

    def register(self, channel: str, forwarder: Forwarder) -> None:
        self._forwarders[channel] = forwarder
        self._available.set()

    def unregister(self, channel: str) -> None:
        self._forwarders.pop(channel, None)
        if not self._forwarders:
            self._available.clear()

    @property
    def available(self) -> bool:
        return bool(self._forwarders)

    async def wait_available(self, timeout: float) -> bool:
        """Wait until a channel can forward requests. False when none could within `timeout`."""
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._available.wait(), timeout)
        return self.available

    async def ask(self, interrupt_id: str, title: str, request: dict[str, Any], timeout: float) -> Decision | None:
        """The user's decision, or None when no channel took the request or nobody answered in time."""
        waiting: asyncio.Future[Decision] = asyncio.get_running_loop().create_future()
        self._waiting[interrupt_id] = waiting
        try:
            if not await self._forward(interrupt_id, title, request):
                await self._expired(interrupt_id, "no chat channel could show it")
                return None
            with contextlib.suppress(TimeoutError):
                return await asyncio.wait_for(waiting, timeout)
            await self._expired(interrupt_id, f"nobody answered within {round(timeout / 60)} minutes")
            return None
        finally:
            self._waiting.pop(interrupt_id, None)

    async def wait(
        self, interrupt_id: str, title: str, request: dict[str, Any], channels: Collection[str] = ()
    ) -> Decision:
        """The user's decision, however long it takes: forwarded to those of `channels` that can show it, and
        answered there or by `answer`."""
        waiting: asyncio.Future[Decision] = asyncio.get_running_loop().create_future()
        self._waiting[interrupt_id] = waiting
        try:
            await self._forward(interrupt_id, title, request, channels)
            return await waiting
        finally:
            self._waiting.pop(interrupt_id, None)

    def answer(self, interrupt_id: str, decision: Decision, channel: str = "app") -> bool:
        """Pass on a decision, given on `channel` (a chat channel's name, or the apps). False when that request isn't
        waiting any more."""
        waiting = self._waiting.get(interrupt_id)
        if waiting is None or waiting.done():
            return False
        if self._log is not None:
            self._log.answered_soon(interrupt_id, decision, channel)
        waiting.set_result(decision)
        return True

    async def _forward(
        self, interrupt_id: str, title: str, request: dict[str, Any], channels: Collection[str] | None = None
    ) -> bool:
        """To every channel that can forward, or only those of `channels`."""
        delivered = False
        for channel, forwarder in list(self._forwarders.items()):
            if channels is not None and channel not in channels:
                continue
            try:
                await forwarder.forward(interrupt_id, title, request)
                delivered = True
                if self._log is not None:
                    await self._log.sent(interrupt_id, channel)
            except DeliveryError as e:
                logger.warning("Couldn't forward an approval on %s: %s", channel, e)
        return delivered

    async def _expired(self, interrupt_id: str, note: str) -> None:
        if self._log is not None:
            await self._log.expired(interrupt_id, note)
