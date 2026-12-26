"""Digests archived parts of conversations (pending.py) into memory: an episode, profile updates
and facts (digest.py), and the open loops they leave or close (core/proactive/loops.py). Off the reply's
path, so a new epoch waits only for its summary.

The daemon runs it as a supervised task: it writes at start, which catches parts the daemon stopped
before digesting, and again after every new part. One part at a time, so two digests never save
over each other's profile. A part that fails stays, and is tried again at the next change or start.
Stopping cuts a digest short, so a model call that never answers can't hold the daemon's restart:
the part stays and is written at the next start.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from typing import Protocol

from langchain_core.messages import BaseMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore

from lo9i.core.bus import EventBus
from lo9i.core.config import settings
from lo9i.core.conversation import pending
from lo9i.core.conversation.digest import Digester, DigestInput, MemoryDigest
from lo9i.core.conversation.display import shown
from lo9i.core.conversation.pending import PendingPart
from lo9i.core.conversation.routed import without_routed
from lo9i.core.conversation.transcript import render
from lo9i.core.memory import episodes, facts, profile
from lo9i.core.memory.embedder import EmbeddingError
from lo9i.core.memory.facts import Fact
from lo9i.core.proactive import loops
from lo9i.core.waiting import first

logger = logging.getLogger(__name__)

# Saved facts closest to each of the user's messages, given to the digest besides the most recent ones.
_RELATED_PER_MESSAGE = 3
# The user's messages they're looked up for: the latest of the part.
_MESSAGES_LOOKED_UP = 20


class RelatedFacts(Protocol):
    async def facts_near(self, user_id: str, texts: Sequence[str], limit_each: int) -> list[Fact]: ...


class MemoryWriter:
    name = "memory writer"

    def __init__(
        self,
        store: BaseStore,
        checkpointer: BaseCheckpointSaver,
        bus: EventBus,
        digester: Callable[[], Digester],
        related: RelatedFacts,
    ) -> None:
        """`digester` gives the current one: it changes with the model. `related` finds saved facts by meaning."""
        self._store = store
        self._checkpointer = checkpointer
        self._bus = bus
        self._digester = digester
        self._related = related

    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            # Taken before writing, so a part added during the write starts another one.
            after = self._bus.last_id
            await first(stop.wait(), self.write_all())
            await first(stop.wait(), self._next_part(after))

    async def write_all(self) -> None:
        for user_id in await pending.users(self._store):
            for part in await pending.load_all(self._store, user_id):
                await self._write_logged(user_id, part)

    async def _write_logged(self, user_id: str, part: PendingPart) -> None:
        try:
            await self._write(user_id, part)
        except Exception:
            logger.exception("Couldn't save memory from conversation %s", part.thread_id)

    async def _write(self, user_id: str, part: PendingPart) -> None:
        """A part whose conversation was deleted has no messages left, and nothing to learn. The messages the inbox
        sent on are left out with its lines for them: what came of them is learned where they went, and the inbox's
        part alone would read as asked and left undone, an open loop that isn't."""
        messages = without_routed((await self._messages(part.thread_id))[part.start : part.end])
        if messages:
            digest = await self._digester()(await self._input(user_id, part, messages))
            await self._save(user_id, part, digest)
        await pending.remove(self._store, user_id, part)

    async def _messages(self, thread_id: str) -> list[BaseMessage]:
        saved = await self._checkpointer.aget_tuple({"configurable": {"thread_id": thread_id}})
        return saved.checkpoint["channel_values"].get("messages", []) if saved else []

    async def _input(self, user_id: str, part: PendingPart, messages: Sequence[BaseMessage]) -> DigestInput:
        return DigestInput(
            previous_summary=part.previous_summary,
            profile=await profile.load(self._store, user_id),
            facts=await self._facts(user_id, messages),
            transcript=render(messages),
            open_loops=await loops.open_loops(self._store, user_id),
        )

    async def _facts(self, user_id: str, messages: Sequence[BaseMessage]) -> list[Fact]:
        """The most recent facts, and older ones close to what the user said, so the digest neither saves
        again what's known nor misses a saved fact the part shows is outdated."""
        recent = await facts.load(self._store, user_id, settings.memory_max_facts)
        known = {f.id for f in recent}
        return [*recent, *(f for f in await self._near(user_id, messages) if f.id not in known)]

    async def _near(self, user_id: str, messages: Sequence[BaseMessage]) -> list[Fact]:
        """Without the embedding model (still downloading, or failing), the digest gets the recent facts only."""
        said = [m.text for m in shown(messages) if m.role == "user" and m.text.strip()][-_MESSAGES_LOOKED_UP:]
        try:
            return await self._related.facts_near(user_id, said, _RELATED_PER_MESSAGE)
        except EmbeddingError:
            logger.warning("Couldn't look up saved facts related to conversation; digesting with recent ones only.")
            return []

    async def _save(self, user_id: str, part: PendingPart, digest: MemoryDigest) -> None:
        await self._update_profile(user_id, part, digest)
        for text in digest.new_facts:
            await facts.add(self._store, user_id, text)
        for fact_id in digest.outdated_fact_ids:
            await facts.remove(self._store, user_id, fact_id)
        await episodes.save(
            self._store, user_id, episodes.Episode(part.started_at, part.ended_at, digest.episode_summary)
        )
        await self._keep_loops(user_id, part, digest)

    async def _update_profile(self, user_id: str, part: PendingPart, digest: MemoryDigest) -> None:
        """An update that's refused is only logged: the rest of the digest is saved, and the part isn't tried again,
        as the model would likely answer the same."""
        if not digest.profile_updates:
            return
        current = await profile.load(self._store, user_id)
        changed, refused = profile.updated(current, digest.profile_updates)
        if changed != current:
            await profile.save(self._store, user_id, changed)
        if refused:
            logger.warning("Left out profile updates from conversation %s: %s", part.thread_id, "; ".join(refused))

    async def _keep_loops(self, user_id: str, part: PendingPart, digest: MemoryDigest) -> None:
        """What the part left open becomes open loops of its conversation; what it shows done is closed."""
        for item in digest.open_items:
            await loops.add(self._store, user_id, item, "conversation", part.thread_id)
        still_open = {loop.id for loop in await loops.open_loops(self._store, user_id)}
        for loop_id in dict.fromkeys(i for i in digest.done_loop_ids if i in still_open):
            await loops.close(self._store, user_id, loop_id, "done")

    async def _next_part(self, after: int) -> None:
        async for event in self._bus.subscribe(after):
            if event.kind == "memory_pending":
                return
