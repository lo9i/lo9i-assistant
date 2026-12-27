"""Usage for clients: tool and skill calls, the tokens model calls took, one conversation's stats, and the spending
limits (core/usage/limits.py)."""

from dataclasses import dataclass, replace
from datetime import datetime

from lo9i.core import conversations
from lo9i.core.agent.conversations import ConversationsMixin
from lo9i.core.config import settings
from lo9i.core.conversation import handoffs, own_model
from lo9i.core.conversation.epochs import estimate_tokens
from lo9i.core.jobs import store as jobs
from lo9i.core.usage import limits
from lo9i.core.usage.limits import SpendingLimits
from lo9i.core.usage.log import TokenReport, UsageReport

__all__ = ["ConversationStats", "SpendingStatus", "TokenReport", "UsageMixin", "UsageReport"]

# What counts as a message in a conversation's stats: what the user and the assistant said (a coding task it wrote
# for its agent too), not tool calls.
_MESSAGE_ROLES = ("user", "assistant", "brief")


@dataclass(frozen=True)
class ConversationStats:
    """`input_tokens` counts the cache reads too. `started_at` is None for a conversation not in the list
    (a new one before its first message). The context is the assistant's or, while the conversation is handed
    to an agent, that agent's (`context_agent` its name), as it last said, while it works too; 0 when it's not
    known."""

    thread_id: str
    messages: int
    model_calls: int
    input_tokens: int
    cache_read_tokens: int
    output_tokens: int
    tool_calls: int
    started_at: str | None
    context_tokens: int = 0
    context_limit: int = 0
    context_agent: str = ""


@dataclass(frozen=True)
class SpendingStatus:
    """The spending limits, and what was spent today overall, in US dollars as the usage report prices it."""

    limits: SpendingLimits
    spent_today: float


class UsageMixin(ConversationsMixin):
    async def spending(self) -> SpendingStatus:
        return SpendingStatus(await limits.load(self._storage.store), await self._budget.spent_today())

    async def set_spending_limits(self, changed: SpendingLimits) -> SpendingStatus:
        """Raises SpendingLimitsError. A `settings` event tells the apps."""
        await limits.save(self._storage.store, changed)
        return await self.spending()

    async def usage_report(self, days: int = 7, since: datetime | None = None) -> UsageReport:
        """The last `days` days, or since `since` when given (the start of the user's day, for today)."""
        return await self._storage.usage.report(days, since)

    async def token_report(self, days: int = 7, since: datetime | None = None) -> TokenReport:
        """Tokens and cost by day, model, purpose, channel, conversation and job (with titles), skill and tool, over the
        last `days` days or since `since`."""
        report = await self._storage.usage.token_report(days, since)
        titles = {c.thread_id: c.title for c in await conversations.recent(self._storage.store, settings.owner_id)}
        for row in report.by_conversation:
            row.label = titles.get(row.name, "")
        job_titles = await jobs.titles(self._storage.store, settings.owner_id)
        for row in report.by_job:
            row.label = job_titles.get(row.name, "")
        return report

    async def conversation_stats(self, user_id: str, thread_id: str) -> ConversationStats:
        """Its messages, the tokens and tool calls it took, and when it started and was last written in."""
        shown = await self.conversation_messages(thread_id)
        usage = await self._storage.usage.thread_usage(thread_id)
        listed = await conversations.load(self._storage.store, user_id, thread_id)
        context, limit, agent = await self._context(user_id, thread_id)
        return ConversationStats(
            thread_id=thread_id,
            messages=sum(m.role in _MESSAGE_ROLES for m in shown),
            model_calls=usage.model_calls,
            input_tokens=usage.input_tokens,
            cache_read_tokens=usage.cache_read_tokens,
            output_tokens=usage.output_tokens,
            tool_calls=usage.tool_calls,
            started_at=listed.started_at if listed else None,
            context_tokens=context,
            context_limit=limit,
            context_agent=agent,
        )

    async def _context(self, user_id: str, thread_id: str) -> tuple[int, int, str]:
        """The tokens in the conversation's context, its limit, and the agent's name when it's an agent's."""
        handoff = await handoffs.current(self._storage.store, user_id, thread_id)
        if handoff is not None:
            used = await self.agent_tasks.context(handoff.server, thread_id, handoff.folder)
            return (used.tokens, used.window, handoff.name) if used else (0, 0, handoff.name)
        state = (await self._graph.aget_state({"configurable": {"thread_id": thread_id}})).values
        # Against the model the conversation answers with (conversation/own_model.py).
        own = await own_model.for_run(self._storage.store, user_id, thread_id, self._model.provider)
        model = replace(self._model, model=own or self._model.model)
        return (estimate_tokens(state) if state.get("messages") else 0), await self._windows.of(model), ""
