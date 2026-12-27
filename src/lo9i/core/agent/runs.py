import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from datetime import UTC, datetime
from typing import Any, cast

import httpx
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from lo9i.core import checkpoints, conversations, i18n, observability
from lo9i.core.agent.locking import LockingMixin
from lo9i.core.agent.search import SearchMixin
from lo9i.core.agent.session import Session
from lo9i.core.agent.thread_files import ThreadFilesMixin
from lo9i.core.anonymous import is_anonymous
from lo9i.core.context import UNATTENDED_CHANNEL, Context
from lo9i.core.conversation import failed, held
from lo9i.core.conversation.held import HeldRun
from lo9i.core.conversation.oversized import ConversationTooLargeError
from lo9i.core.events import ApprovalRequired, Cancelled, Done, Error, Event, Held, declined
from lo9i.core.health import HealthLog
from lo9i.core.i18n import Texts, said, translatable
from lo9i.core.llm.errors import StreamBrokenError
from lo9i.core.skills.tracker import SkillScriptTracker
from lo9i.core.stream_events import approval_events, to_events
from lo9i.core.to_the_end import settled, to_the_end
from lo9i.core.usage.budget import OverBudgetError
from lo9i.core.usage.log import UsageLog
from lo9i.core.usage.meter import CHANNEL, CONVERSATION
from lo9i.core.usage.tracker import UsageTracker

logger = logging.getLogger(__name__)

# The result of a tool call that a cancelled run never finished. Every tool call needs a result
# before the model is called again.
_CANCELLED_TOOL = "[cancelled by the user before it finished]"
ANONYMOUS_ENDED = said("This anonymous conversation ended and was deleted. Start a new one.")
# How much of an error a chat channel's line about a failed run says.
_REASON_CHARS = 80


class RunsMixin(LockingMixin, SearchMixin, ThreadFilesMixin):
    """Executes one graph run and translates it into events. A run can be cancelled."""

    async def cancel(self, thread_id: str) -> bool:
        """Stop the conversation's run in progress; its events end with Cancelled. Returns
        whether a run was in progress."""
        task = self._active_runs.get(thread_id)
        if task is None or task.done():
            return False
        task.cancel()
        return True

    def runs_in_progress(self) -> int:
        return self._open_runs

    def cancel_runs(self) -> int:
        """Stops every run in progress, as `cancel` does; a restart or stop waiting for them goes ahead
        (daemon/shutdown.py). Returns how many it stopped."""
        running = [task for task in self._active_runs.values() if not task.done()]
        for task in running:
            task.cancel()
        return len(running)

    async def hold_runs(self) -> None:
        """Returns once no run is in progress, and from then on keeps new ones instead of running them
        (core/conversation/held.py), each answered with Held, until `release_runs`: an update installs
        (daemon/updates.py), and a run started meanwhile would run the old code against the new files. The daemon
        runs the kept ones once it's back on the update (daemon/held.py)."""
        while self._open_runs:
            await self._no_runs.wait()
        self._held = True

    def release_runs(self) -> None:
        """The update failed and nothing restarts: the runs kept meanwhile run now (a `runs_released` event)."""
        self._held = False
        self.bus.publish("runs_released")

    def runs_held(self) -> bool:
        return self._held

    async def until_no_runs(self) -> None:
        """Returns once no conversation has a run in progress, each one's cleanup done (a cancelled run's open tool
        calls answered, the conversation indexed and pruned), so the service can be closed after."""
        await self._no_runs.wait()

    async def _run(
        self, session: Session, input: Any, text: str = "", brief: str = "", notice: str = "", resent: bool = False
    ) -> AsyncIterator[Event]:
        """`text`, `brief`, `notice` and `resent`: what the run is announced with (daemon/runs.py), kept with it when
        runs are held, so it's announced the same when it runs later."""
        kept = held.kept_input(input)
        again = HeldRun(session.thread_id, session.channel, kept, text, brief, notice, resent, session.origin)
        async for event in self._run_with(session, lambda: self._run_events(session, input), again):
            yield event

    async def _run_with(
        self, session: Session, events: Callable[[], AsyncIterator[Event]], again: HeldRun
    ) -> AsyncIterator[Event]:
        """A run of the conversation: the graph's, or a handed-off agent's (handoffs.py). One at a time
        per conversation, cancellable, and indexed (its messages and files) and pruned when it ends. While runs
        are held, `again` is kept to run later instead (core/agent/held.py); one kept already (its id set) stops
        being kept as it runs, and doesn't run when it ran already."""
        async with self._thread_lock(session.thread_id):
            # Checked with the lock held, right before counting the run: one waiting for the lock when runs were
            # held is kept too.
            if self._held:
                yield Held(again.id or await held.keep(self._storage.store, session.user_id, again))
                return
            if again.id and not await held.take(self._storage.store, session.user_id, again.id):
                return
            with self._open_run():
                await self._mark_start(session.thread_id)
                await self._mark_waiting(session.user_id, session.thread_id, False)
                # Nothing is awaited from here until `cancel` can stop the run, so one ending the conversation does.
                if session.thread_id in self._ended_anonymous:
                    events = self._anonymous_ended
                try:
                    async for event in self._cancellable(session, events):
                        yield event
                finally:
                    # Also when the reader went away: the run has ended all the same.
                    await to_the_end(self._after_run(session))
                    self._run_starts.pop(session.thread_id, None)

    async def _anonymous_ended(self) -> AsyncIterator[Event]:
        yield Error((await i18n.chosen(self._storage.store)).shown(ANONYMOUS_ENDED))

    async def _mark_waiting(self, user_id: str, thread_id: str, waiting: bool) -> bool:
        async with self._conversations_lock:
            return await conversations.mark_waiting(self._storage.store, user_id, thread_id, waiting)

    async def settle_waiting(self, user_id: str) -> int:
        """Marks the conversations waiting for the user's answer as they are now: those that stopped before the mark
        existed, or whose run a stop of the daemon cut short. Returns how many changed."""
        store = self._storage.store
        listed = [*await conversations.recent(store, user_id), *await conversations.anonymous(store, user_id)]
        interrupted = set(await checkpoints.interrupted(self._storage.checkpointer))
        changed = 0
        for thread_id in [c.thread_id for c in listed if c.waiting or c.thread_id in interrupted]:
            async with self._thread_lock(thread_id):
                waiting = bool(await self.pending_approvals(thread_id))
                changed += await self._mark_waiting(user_id, thread_id, waiting)
        return changed

    async def _after_run(self, session: Session) -> None:
        waiting = bool(await self.pending_approvals(session.thread_id))
        await self._mark_waiting(session.user_id, session.thread_id, waiting)
        if is_anonymous(session.thread_id):
            # Its time without activity (core/agent/anonymous.py) counts from the reply, not from the message.
            async with self._conversations_lock:
                now = datetime.now(UTC).isoformat()
                await conversations.still_active(self._storage.store, session.user_id, session.thread_id, now)
        await self._index_after_run(session.user_id, session.thread_id)
        await self._index_files_after_run(session.user_id, session.thread_id)
        await checkpoints.prune(self._storage.checkpointer, session.thread_id)

    @contextlib.contextmanager
    def _open_run(self) -> Iterator[None]:
        """Counts the run from its start to the end of its cleanup: a restart or stop waits for that, not only for
        the graph (daemon/shutdown.py)."""
        self._open_runs += 1
        self._no_runs.clear()
        try:
            yield
        finally:
            self._open_runs -= 1
            if not self._open_runs:
                self._no_runs.set()

    async def _mark_start(self, thread_id: str) -> None:
        """Where the run starts in its conversation's messages: while it runs, history a client follows it with
        stops there (`messages_before_run`), since the client replays the run's events from its start."""
        state = await self._graph.aget_state({"configurable": {"thread_id": thread_id}})
        self._run_starts[thread_id] = len(state.values.get("messages", []))

    async def prune_checkpoints(self) -> int:
        """Prunes the conversations saved before runs pruned their own (core/checkpoints.py), one at a
        time under its lock. Returns how many checkpoints went."""
        pruned = 0
        for thread_id in await checkpoints.prunable(self._storage.checkpointer):
            async with self._thread_lock(thread_id):
                pruned += await checkpoints.prune(self._storage.checkpointer, thread_id)
        return pruned

    async def _cancellable(self, session: Session, produce: Callable[[], AsyncIterator[Event]]) -> AsyncIterator[Event]:
        """Runs in a task of its own, so `cancel` stops the run and never the caller reading the events
        (the run hub, a Telegram handler)."""
        events: asyncio.Queue[Event | None] = asyncio.Queue()
        task = asyncio.create_task(self._produce(session.thread_id, produce, events))
        # A callback, not a `finally` in the task: a task cancelled before it starts never runs one.
        task.add_done_callback(lambda _: events.put_nowait(None))
        self._active_runs[session.thread_id] = task
        try:
            while (event := await events.get()) is not None:
                yield event
        finally:
            self._active_runs.pop(session.thread_id, None)
            task.cancel()  # Stops the graph when the caller stops reading; no-op once it's done.
            # What it writes as it winds down (a handed-off agent's turn) is part of the run.
            await to_the_end(settled(task))
        if task.cancelled():
            await self._answer_open_tool_calls(session.thread_id)
            yield Cancelled()

    async def _produce(
        self, thread_id: str, produce: Callable[[], AsyncIterator[Event]], events: asyncio.Queue[Event | None]
    ) -> None:
        try:
            async for event in produce():
                events.put_nowait(event)
        except OverBudgetError as e:
            # Not a fault: the run ends where the user's limit said, and the message says why.
            logger.info("A run in %s reached a spending limit: %s", thread_id, e)
            events.put_nowait(Error(_shown(e, await i18n.chosen(self._storage.store)), over_budget=True))
        except Exception as e:
            # The apps show only the message; the log keeps where it came from.
            logger.exception("A run in %s failed", thread_id)
            events.put_nowait(Error(_shown(e, await i18n.chosen(self._storage.store)), failed=_reason(e)))

    async def pending_approvals(self, thread_id: str) -> list[ApprovalRequired]:
        """The approvals the conversation's run stopped for, still waiting for an answer."""
        return await self._pending_approvals({"configurable": {"thread_id": thread_id}})

    async def _answer_open_tool_calls(self, thread_id: str) -> None:
        """A run cancelled while tools ran leaves calls without results. They get one saying so,
        appended like any tool result, so the next model call is valid."""
        config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
        state = await self._graph.aget_state(config)
        results = [
            ToolMessage(_CANCELLED_TOOL, tool_call_id=c["id"], name=c["name"]) for c in _open_calls(state.values)
        ]
        if results:
            await self._graph.aupdate_state(config, {"messages": results}, as_node="tools")

    async def _run_events(self, session: Session, input: Any) -> AsyncIterator[Event]:
        config = _run_config(session, self._storage.usage, self._health)
        if isinstance(input, Command) and isinstance(input.resume, dict):
            await self._record_answers(session, input.resume)
        try:
            declining = self._declining(session, config, input)
            async for event in _until_error(declining, lambda: self._stream(session, input, config)):
                yield event
                if isinstance(event, Error):
                    return
        except Exception as e:
            await self._mark_failed(session.thread_id, e)
            raise
        if not await self._pending_approvals(config):
            yield Done()

    async def _declining(self, session: Session, config: RunnableConfig, input: Any) -> AsyncIterator[Event]:
        """A new message while the run waits for an answer: what it waits for is declined (an approval rejected, a
        question skipped), and its tool calls finish with that, stopping before the model reads them, so the new
        message is the next thing it answers. Nothing for the answer itself (a Command)."""
        while not isinstance(input, Command) and (pending := await self._pending_approvals(config)):
            answers = {a.interrupt_id: declined(a.request) for a in pending}
            await self._record_answers(session, answers)
            async for event in self._stream(session, Command(resume=answers), config, stop_before=("agent",)):
                yield event

    async def _record_answers(self, session: Session, answers: dict[str, Any]) -> None:
        """Into the approvals' record (core/approval_log/), as answered where the run is: those answered on a chat
        channel or that nobody answered (a scheduled run's) were recorded so already."""
        for interrupt_id, decision in answers.items():
            if isinstance(decision, dict):
                await self._storage.approvals.answered(interrupt_id, decision, session.channel)

    async def _mark_failed(self, thread_id: str, error: Exception) -> None:
        """Records the failure in the conversation (conversation/failed.py), with the step the checkpoint says it
        failed at. A mark that can't be written leaves the checkpoint's error, which the doctor reads too."""
        config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
        try:
            state = await self._graph.aget_state(config)
            step = next((t.name for t in state.tasks if t.error is not None), "")
            # In English whatever the language: the health check groups failures by what they say.
            mark = failed.mark(_shown(error, i18n.texts("en")), step)
            await self._graph.aupdate_state(config, {"messages": [mark]}, as_node="agent")
        except Exception:
            logger.exception("Couldn't record the failed run in %s", thread_id)

    async def _stream(
        self, session: Session, input: Any, config: RunnableConfig, stop_before: Sequence[str] = ()
    ) -> AsyncIterator[Event]:
        context = self._run_context(session.user_id, session.channel)
        async for namespace, mode, data in self._graph.astream(
            input,
            config,
            context=context,
            stream_mode=["messages", "updates", "custom"],
            subgraphs=True,
            interrupt_before=list(stop_before) or None,
        ):
            # astream types its items as `dict | Any`; with subgraphs=True they're (namespace, mode, data).
            for event in to_events(cast(tuple[str, ...], namespace), mode, data):
                if isinstance(event, ApprovalRequired):
                    await self._record_asked(session, event)
                yield event

    async def _record_asked(self, session: Session, asked: ApprovalRequired) -> None:
        """Into the approvals' record (core/approval_log/), shown where the run is: a scheduled run's shows nowhere
        until the scheduler forwards it to the chat channels (core/approvals.py)."""
        shown = [] if session.channel == UNATTENDED_CHANNEL else [session.channel]
        await self._storage.approvals.asked(asked.interrupt_id, asked.request, session.thread_id, shown)

    def _run_context(self, user_id: str, channel: str) -> Context:
        """What a run's nodes and tools get. Subagents aren't sent off in the background from a scheduled run: it ends
        with its reply, and nobody would hear theirs."""
        unattended = channel == UNATTENDED_CHANNEL
        return Context(
            user_id=user_id,
            channel=channel,
            bus=self.bus,
            outbox=self.outbox,
            secrets=self.secrets,
            forwards_approvals=self.approvals.available,
            session_approvals=self.session_approvals,
            approval_log=self._storage.approvals,
            search=self._storage.search,
            past_outputs=self._past_outputs,
            recall=self._recall,
            similar=self._similar,
            subagents=self._subagents,
            background=None if unattended else self.background_subagents,
            mcp=self.mcp,
        )

    async def _pending_approvals(self, config: RunnableConfig) -> list[ApprovalRequired]:
        state = await self._graph.aget_state(config)
        return approval_events(state.interrupts)


def _shown(error: Exception, texts: Texts) -> str:
    """The error as the apps show it: an error written for the user as it is, any other with its type."""
    if isinstance(error, ConversationTooLargeError | OverBudgetError | StreamBrokenError):
        return texts.shown(error)
    return f"{type(error).__name__}: {texts.shown(error)}"


def _reason(error: BaseException) -> str:
    """Why the run failed, in a few words: a connection error (the model unreachable, a dropped stream), else the
    error as it's shown, cut short."""
    cause, seen = error, set()
    while cause is not None and id(cause) not in seen:
        if (
            isinstance(cause, ConnectionError | TimeoutError | httpx.TransportError)
            or "Connection" in type(cause).__name__
        ):
            return translatable("connection error")
        seen.add(id(cause))
        cause = cause.__cause__ or cause.__context__
    text = " ".join(i18n.message(error).split()) or type(error).__name__
    return text if len(text) <= _REASON_CHARS else text[: _REASON_CHARS - 1] + "…"


async def _until_error(first: AsyncIterator[Event], then: Callable[[], AsyncIterator[Event]]) -> AsyncIterator[Event]:
    """`first`'s events, then `then`'s, unless `first` ended with an error."""
    async for event in first:
        yield event
        if isinstance(event, Error):
            return
    async for event in then():
        yield event


def _open_calls(values: dict[str, Any]) -> list[dict[str, Any]]:
    """Tool calls of the last assistant message that have no result yet."""
    messages: list[BaseMessage] = values.get("messages", [])
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    last = next((m for m in reversed(messages) if isinstance(m, AIMessage)), None)
    return [dict(c) for c in last.tool_calls if c["id"] not in answered] if last else []


def _run_config(session: Session, usage: UsageLog, health: HealthLog) -> RunnableConfig:
    tracker = UsageTracker(usage, session.thread_id, session.channel)
    kept = [*observability.callbacks(), SkillScriptTracker(health)]
    return {
        "configurable": {"thread_id": session.thread_id},
        # An anonymous conversation's words go to no trace, nor to a skill's record of failures.
        "callbacks": [tracker] if is_anonymous(session.thread_id) else [*kept, tracker],
        "metadata": {
            CONVERSATION: session.thread_id,
            CHANNEL: session.channel,
            "langfuse_user_id": session.user_id,
            "langfuse_session_id": session.thread_id,
            "langfuse_tags": [session.channel],
        },
    }
