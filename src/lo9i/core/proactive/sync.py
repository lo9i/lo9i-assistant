"""The nightly review's check of open loops against the conversations they came from: a loop whose conversation was
written in since it was added or opened again is shown to the worker model with a short excerpt of that conversation
(its latest running summary and the end of its messages), and the model says which the conversation settled, done or
dropped. One structured call for all of them, made only when there's such a loop."""

from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore

from lo9i.core import conversations
from lo9i.core.conversation import prompts, summaries
from lo9i.core.conversation.transcript import render
from lo9i.core.proactive import loops
from lo9i.core.proactive.model import LoopSyncDraft, OpenLoop

# The conversations shown, at most: those written in most recently.
_CONVERSATIONS = 15
_SUMMARY_CHARS = 400
_TAIL_CHARS = 1200


class LoopSync:
    def __init__(
        self,
        store: BaseStore,
        checkpointer: BaseCheckpointSaver,
        model: Callable[[], Runnable[list[BaseMessage], Any]],
        user_id: str,
    ) -> None:
        self._store = store
        self._checkpointer = checkpointer
        self._model = model
        self._user_id = user_id

    async def settle(self) -> int:
        """Closes the loops their conversations settled; how many."""
        shown = await self._shown()
        if not shown:
            return 0
        kept_summaries = await summaries.of_user(self._store, self._user_id)
        excerpts = [await self._excerpt(c, kept, kept_summaries.get(c.thread_id, "")) for c, kept in shown]
        message = HumanMessage("\n\n".join(excerpts))
        answer = await self._model().ainvoke([SystemMessage(prompts.load("loop_sync")), message])
        draft = LoopSyncDraft.model_validate(answer)
        return await self._close({o.id for _, kept in shown for o in kept}, draft)

    async def _shown(self) -> list[tuple[conversations.Conversation, list[OpenLoop]]]:
        """Each conversation written in since one of its loops was touched, with those loops, the latest first."""
        by_thread: dict[str, list[OpenLoop]] = defaultdict(list)
        for loop in await loops.open_loops(self._store, self._user_id):
            if loop.thread_id and not loop.plugin:
                by_thread[loop.thread_id].append(loop)
        written = [
            (c, kept)
            for c in await conversations.recent(self._store, self._user_id)
            if (kept := [o for o in by_thread.get(c.thread_id, []) if _after(c.updated_at, o)])
        ]
        return written[:_CONVERSATIONS]

    async def _excerpt(self, conversation: conversations.Conversation, kept: list[OpenLoop], summary: str) -> str:
        saved = await self._checkpointer.aget_tuple({"configurable": {"thread_id": conversation.thread_id}})
        messages = saved.checkpoint["channel_values"].get("messages", []) if saved else []
        lines = [f"## {conversation.title or '(untitled)'}", "Open loops from it:", loops.render(kept)]
        lines += [f"Summary: {summary[:_SUMMARY_CHARS]}"] if summary else []
        lines += [f"Latest messages:\n{render(messages)[-_TAIL_CHARS:]}"]
        return "\n".join(lines)

    async def _close(self, shown_ids: set[str], draft: LoopSyncDraft) -> int:
        done = [i for i in dict.fromkeys(draft.done_loop_ids) if i in shown_ids]
        dropped = [i for i in dict.fromkeys(draft.dropped_loop_ids) if i in shown_ids and i not in done]
        for loop_id in done:
            await loops.close(self._store, self._user_id, loop_id, "done")
        for loop_id in dropped:
            await loops.close(self._store, self._user_id, loop_id, "dismissed")
        return len(done) + len(dropped)


def _after(updated_at: str, loop: OpenLoop) -> bool:
    return _moment(updated_at) > _moment(loop.touched_at or loop.created_at)


def _moment(at: str) -> datetime:
    """A time saved as ISO 8601; one saved without a zone is in UTC."""
    moment = datetime.fromisoformat(at)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
