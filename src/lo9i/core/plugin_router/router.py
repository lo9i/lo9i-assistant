"""Picks the plugins a user message probably needs, for the graph to load before the model answers (core/graph.py)."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence

import httpx
from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.store.base import BaseStore

from lo9i.core.conversation import prompts, turn_header
from lo9i.core.plugin_loading import Catalog
from lo9i.core.plugin_router import decisions, setting
from lo9i.core.plugin_router.decisions import DecisionError, DecisionModel
from lo9i.core.plugin_router.descriptions import describe
from lo9i.core.plugin_router.setting import PluginRouterSetting

logger = logging.getLogger(__name__)

# How long a turn waits for the picks. Asking about 20 plugins takes about 1.9 s on an M-series Mac.
WAIT_SECONDS = 3.0
# What it reads of the user's message and, for one that follows up, of the one before it.
_MAX_MESSAGE = 2000
_MAX_BEFORE = 300


class PluginRouter:
    def __init__(
        self,
        store: BaseStore,
        model_of: Callable[[PluginRouterSetting], Awaitable[DecisionModel]],
        transport: httpx.AsyncBaseTransport | None = None,
        wait_seconds: float = WAIT_SECONDS,
    ) -> None:
        """`model_of`: the model a setting names, where its provider is now (core/agent/plugin_router.py).
        `transport` replaces the network in tests."""
        self._store = store
        self._model_of = model_of
        self._transport = transport
        self._wait_seconds = wait_seconds
        # A request no turn waits for any more. It isn't cancelled: Ollama drops a model it's loading when the
        # request goes away, so one slow to load would never be ready.
        self._late: asyncio.Task[dict[str, float]] | None = None
        # The model that last failed, so a failure is logged once and not every turn.
        self._failing: DecisionModel | None = None

    async def pick(self, messages: Sequence[BaseMessage], deferred: Catalog) -> set[str]:
        """Those of `deferred`, the plugins and groups not loaded yet, that the last of `messages` probably needs;
        none when the router is off or its model doesn't answer in time. Never raises for that."""
        current = await setting.load(self._store)
        state = _state(messages)
        if not current.enabled or not deferred or not state or self._busy():
            return set()
        model = await self._model_of(current)
        likely = await self._ask(model, state, await asyncio.to_thread(_questions, deferred))
        return {name for name, chance in likely.items() if name in deferred and chance >= current.threshold}

    def _busy(self) -> bool:
        return self._late is not None and not self._late.done()

    async def _ask(self, model: DecisionModel, state: str, questions: dict[str, str]) -> dict[str, float]:
        asking = asyncio.create_task(decisions.ask(model, state, questions, self._transport))
        asking.add_done_callback(_settle)
        self._late = asking
        done, _ = await asyncio.wait({asking}, timeout=self._wait_seconds)
        if not done:
            self._failed(model, f"no answer in {self._wait_seconds:g} s")
            return {}
        try:
            likely = asking.result()
        except DecisionError as e:
            self._failed(model, str(e))
            return {}
        self._failing = None
        return likely

    def _failed(self, model: DecisionModel, why: str) -> None:
        if self._failing != model:
            logger.info("The plugin router's model didn't answer (%s); plugins load when they're asked for.", why)
        self._failing = model


def _settle(asked: asyncio.Task[dict[str, float]]) -> None:
    """Takes the error of a request no turn waited for, which asyncio would log as never retrieved."""
    if not asked.cancelled():
        asked.exception()


def _questions(deferred: Catalog) -> dict[str, str]:
    question = prompts.load("plugin_router")
    return {name: question.format(description=text) for name, text in describe(deferred).items()}


def _state(messages: Sequence[BaseMessage]) -> str:
    """The user's last message, after the one before it; "" when the last has no words of the user's."""
    said = [turn_header.said(m) for m in messages if isinstance(m, HumanMessage)]
    if not said or not said[-1].strip():
        return ""
    before = said[-2][:_MAX_BEFORE] if len(said) > 1 else ""
    return f"{before}\n{said[-1][:_MAX_MESSAGE]}".strip()
