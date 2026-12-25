"""Everything a conversation started that goes on in the background, in one list for the apps: the subagents sent off
with `delegate(..., background=True)`, the coding agents' sessions `start_task` began, the work plugins do after their
call returned (a download; core/mcp/works.py) and the checks the assistant scheduled for itself (the follow_up tool).
`subagents`, `tasks_beside`, `agent_task_step`, `background_work` and `follow_up_checks` events say it may have
changed."""

from dataclasses import dataclass
from typing import Literal

from lo9i.core.agent.checks import ChecksMixin
from lo9i.core.agent_tasks.beside import TaskSession
from lo9i.core.background_subagents.records import BackgroundSubagent
from lo9i.core.conversation.checks import Check, RanCheck
from lo9i.core.mcp.works import Work

# The start of a result shown: a subagent's whole answer is on its card, and in the conversation.
_RESULT = 2_000

BackgroundKind = Literal["subagent", "coding_task", "plugin", "follow_up"]
# scheduled: a check still to run. waiting: for the user's answer.
BackgroundStatus = Literal["running", "waiting", "scheduled", "done", "failed", "stopped"]


@dataclass
class BackgroundItem:
    # Unique among its kind.
    id: str
    kind: BackgroundKind
    # What it does; a check's words for the user, "" for one without.
    title: str
    status: BackgroundStatus
    # When it started; when it runs, for one scheduled.
    started_at: str
    # "" until it ends.
    ended_at: str = ""
    # Who does it: the coding agent, the plugin, or the subagent a plugin brings; "" for lo9i itself.
    by: str = ""
    # What it's doing now, one line; "" when it doesn't say.
    step: str = ""
    # What came of it, or what went wrong, once it ended.
    result: str = ""


class BackgroundWorkMixin(ChecksMixin):
    async def background_work(self, user_id: str, thread_id: str) -> list[BackgroundItem]:
        """The conversation's: those running first, then those scheduled, soonest first, then those that ended,
        the latest first."""
        results = await self.tasks_beside.results(user_id, thread_id)
        sessions = await self.tasks_beside.listed(user_id, thread_id)
        return ordered(
            [
                *map(_subagent, await self.background_subagents.listed(thread_id)),
                *(_session(s, results.get(s.id, "")) for s in sessions),
                *map(_work, await self.mcp.works.of_thread(user_id, thread_id)),
                *map(_check, await self.follow_up_checks(user_id, thread_id)),
                *map(_ran, await self.ran_checks(user_id, thread_id)),
            ]
        )


def ordered(items: list[BackgroundItem]) -> list[BackgroundItem]:
    scheduled = sorted((i for i in items if i.status == "scheduled"), key=lambda i: i.started_at)
    running = [i for i in items if i.status in ("running", "waiting")]
    ended = [i for i in items if i.status in ("done", "failed", "stopped")]
    return [
        *sorted(running, key=lambda i: i.started_at, reverse=True),
        *scheduled,
        *sorted(ended, key=lambda i: i.ended_at or i.started_at, reverse=True),
    ]


def _subagent(s: BackgroundSubagent) -> BackgroundItem:
    return BackgroundItem(
        s.id, "subagent", s.task, s.status, s.started_at, s.ended_at, s.agent, "" if s.ended else s.step, _cut(s.result)
    )


def _session(s: TaskSession, result: str) -> BackgroundItem:
    return BackgroundItem(
        s.id, "coding_task", s.title, s.status, s.started_at, s.ended_at, s.name, s.step, _cut(result)
    )


def _work(w: Work) -> BackgroundItem:
    return BackgroundItem(w.id, "plugin", w.title, w.status, w.started_at, w.ended_at, w.server, "", w.text)


def _check(c: Check) -> BackgroundItem:
    return BackgroundItem(c.id, "follow_up", c.label, "scheduled", c.due_at)


def _ran(c: RanCheck) -> BackgroundItem:
    return BackgroundItem(c.id, "follow_up", c.label, c.status, c.started_at, c.ended_at, result=_cut(c.error))


def _cut(text: str) -> str:
    return text if len(text) <= _RESULT else text[:_RESULT].rstrip() + "…"
