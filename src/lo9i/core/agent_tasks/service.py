"""The coding agents installed plugins bring, and their tasks. Each task runs in the plugin's worker,
started detached with the plugin's env, keys and login (docs/agent-plugins.md); its records live in the
plugin's data folder (records.py), so tasks outlive a restart of the daemon."""

import asyncio
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langgraph.store.base import BaseStore
from mcp.client.stdio import get_default_environment

from lo9i.core import uploads
from lo9i.core.agent_tasks import sent, workers
from lo9i.core.agent_tasks.records import Context, Task, TaskState, TaskStore, Usage, lost
from lo9i.core.agent_tasks.sessions import Sessions
from lo9i.core.agent_tasks.steps import Upload, streamed
from lo9i.core.agent_tasks.waiting import Measured, Report, at_most, until_ended, withdrawal
from lo9i.core.config import settings
from lo9i.core.i18n import message, said
from lo9i.core.mcp import data_key, folders, keys, logins, servers, user
from lo9i.core.mcp.environment import Environments
from lo9i.core.mcp.logins import SharedLogins
from lo9i.core.mcp.servers import McpServer, McpServerError
from lo9i.core.mcp.task_environment import TaskEnvironmentError, TaskEnvironments
from lo9i.core.secret_store import SecretBox

# The longest a status call waits for a task to finish.
MAX_WAIT_SECONDS = 600

# The longest a withdrawal waits for the worker to say whether it took the message back.
WITHDRAW_SECONDS = 10

# Where the files the user sends an agent are saved, given to its worker (docs/agent-plugins.md).
UPLOADS_ENV = "LO9I_UPLOADS"


class AgentTaskError(Exception):
    """A task couldn't start, wasn't found, or ended without a reply. The text says why, for the user."""


@dataclass(frozen=True)
class CodingAgent:
    # The plugin it comes with.
    server: str
    name: str
    # Its command in the apps (/claude), which hands a conversation to it.
    command: str = ""


@dataclass(frozen=True)
class FoundTask:
    agent: CodingAgent
    state: TaskState


@dataclass(frozen=True)
class TaskWorker:
    """A running task's worker, by the pid it wrote, and the task's folder, which its command names."""

    pid: int
    found: FoundTask
    folder: Path


class AgentTasks:
    def __init__(
        self,
        store: BaseStore,
        secrets: SecretBox,
        environments: Environments,
        shared: SharedLogins,
        folder_variables: TaskEnvironments,
    ) -> None:
        self._store = store
        self._secrets = secrets
        self._environments = environments
        self._shared = shared
        self._folder_variables = folder_variables
        self._agents: dict[str, McpServer] = {}
        # Held while a message is written to a task's inbox, and while the messages a task ended without
        # taking are read: a message is then either among them or refused as sent to a task that has ended.
        self._inboxes = asyncio.Lock()
        # The report of each task a conversation's run follows (`converse`), by task id: a message sent to it shows
        # there as soon as it's written, waiting until the agent takes it, however long its worker takes to pass it
        # on, or if it never does (a worker stuck on a request).
        self._followed: dict[str, Report] = {}

    async def reload(self) -> None:
        """Brings the agents in line with the saved plugins. Called after every change."""
        found = [s for s in await servers.load_all(self._store) if s.enabled and s.agent_worker]
        self._agents = {s.name: s for s in found}

    def agents(self) -> list[CodingAgent]:
        """The installed agents, by plugin name: what the task tools offer."""
        return [_coding_agent(s) for _, s in sorted(self._agents.items())]

    def task_roots(self) -> list[Path]:
        """The folder each installed agent keeps its tasks in."""
        return [_tasks(s).root for _, s in sorted(self._agents.items())]

    def trusted(self, agent: str) -> bool:
        """The user trusts the plugin: its tasks start and stop without asking."""
        server = self._agents.get(agent)
        return server is not None and server.trusted

    async def start(self, agent: str, repository: str, prompt: str, follow_up_of: str = "") -> Task:
        """Raises AgentTaskError for an unknown agent, a folder that doesn't exist or whose variables can't be read,
        or a follow-up of a task still running."""
        server = self._agent(agent)
        folder = _existing_folder(repository)
        session = await self._session_to_continue(server, follow_up_of) if follow_up_of else ""
        variables = await self._variables(str(folder))
        tasks = _tasks(server)
        task = await asyncio.to_thread(tasks.create, str(folder), prompt, session, follow_up_of)
        await self._launch(server, tasks, task, variables)
        return task

    async def state(self, task_id: str) -> FoundTask:
        """Raises AgentTaskError for an unknown task."""
        server = await self._owner(task_id)
        return FoundTask(_coding_agent(server), await asyncio.to_thread(_tasks(server).state, task_id))

    async def conversation(self, task_id: str) -> str:
        """The conversation handed to the agent that the task answers in; "" for a task started with
        start_task. Raises AgentTaskError for an unknown task."""
        server = await self._owner(task_id)
        return await asyncio.to_thread(_tasks(server).conversation, task_id)

    async def wait(self, task_id: str, seconds: int, report: Report | None = None) -> FoundTask:
        """The task's state once it ends or `seconds` pass. `report` gets each step it has written and
        writes meanwhile. Raises AgentTaskError for an unknown task."""
        server = await self._owner(task_id)
        await at_most(_tasks(server), task_id, min(seconds, MAX_WAIT_SECONDS), report)
        return await self.state(task_id)

    async def ended(
        self, task_id: str, report: Report | None = None, seen: int = 0, measured: Measured | None = None
    ) -> FoundTask:
        """The task's state once it ends, however long that takes. `report` gets each step it has written
        and writes meanwhile, after the first `seen` (`written`), and `measured` hears each time it says how full the
        agent's context is. Raises AgentTaskError for an unknown task, or one whose agent isn't installed now."""
        tasks = _tasks(await self._owner(task_id))
        await until_ended(tasks, task_id, report and _as_sent(tasks, task_id, report), measured, seen=seen)
        return await self.state(task_id)

    async def task_context(self, task_id: str) -> Context | None:
        """How full the agent's context is as the task last said, or the one it follows up on until it says
        (TaskStore.context). Raises AgentTaskError for an unknown task, or one whose agent isn't installed now."""
        tasks = _tasks(await self._owner(task_id))
        return await asyncio.to_thread(tasks.context, task_id)

    async def task_usage(self, task_id: str) -> Usage:
        """What the task's model calls took so far (TaskStore.usage). Raises AgentTaskError for an unknown task, or one
        whose agent isn't installed now."""
        tasks = _tasks(await self._owner(task_id))
        return await asyncio.to_thread(tasks.usage, task_id)

    async def written(self, task_id: str) -> tuple[int, int]:
        """How many progress lines the task has written so far, the words streamed included, and how many steps those
        are without them (`steps`). Raises AgentTaskError for an unknown task."""
        tasks = _tasks(await self._owner(task_id))
        lines = await asyncio.to_thread(tasks.progress_after, task_id, 0)
        return len(lines), sum(1 for line in lines if not streamed(line))

    async def recent(self) -> list[FoundTask]:
        """The latest tasks of every agent, newest first."""
        found = [task for server in self._agents.values() for task in await self._recent(server)]
        return sorted(found, key=lambda f: f.state.task.started_at, reverse=True)

    async def workers(self) -> list[TaskWorker]:
        """The workers of every agent's running tasks that wrote their pid."""
        found: list[TaskWorker] = []
        for server in self._agents.values():
            tasks = _tasks(server)
            for task in await self._recent(server):
                if task.state.status == "running" and (pid := await asyncio.to_thread(tasks.pid, task.state.task.id)):
                    found.append(TaskWorker(pid, task, tasks.folder(task.state.task.id)))
        return found

    async def stop(self, task_id: str) -> FoundTask:
        """Stops a running task and every command it started. Raises AgentTaskError for an unknown task."""
        server = await self._owner(task_id)
        await _stop(_tasks(server), task_id)
        return await self.state(task_id)

    async def discard(self, thread_id: str, started: Collection[str] = ()) -> None:
        """Stops and deletes the tasks that answered in the conversation and those of `started`, with all they kept: an
        anonymous conversation ended. What the agent itself keeps of its sessions isn't lo9i's to delete."""
        for server in self._agents.values():
            tasks = _tasks(server)
            answered = await asyncio.to_thread(tasks.of_conversation, thread_id)
            known = {t for t in {*answered, *started} if await asyncio.to_thread(tasks.has, t)}
            for task_id in known:
                await _end(tasks, task_id)
                await asyncio.to_thread(tasks.delete, task_id)
            await asyncio.to_thread(_sessions(server).forget, known)

    async def message(self, task_id: str, text: str, said: str, files: list[Upload]) -> str:
        """Passes `text` on to a running task, whose agent takes it between its steps; its step shows what
        the user `said` and the `files` they sent instead (sent.py), at once in the run following the task, waiting
        until the agent takes it. Raises AgentTaskError for an unknown task, one that isn't running, or an agent
        that takes no messages while it works. Returns its id, which the worker's `user` step for it carries."""
        return await self._tell(task_id, sent.message(text, said, files))

    async def withdraw(self, task_id: str, message_id: str) -> dict[str, Any]:
        """Takes back the message sent to a running task under `message_id` before its agent gets to it, and returns it
        as it was written in the inbox (sent.py): the agent never sees it, and the run following the task shows it
        gone (a `withdrawn` step). Raises AgentTaskError for an unknown task or message, one that isn't running, a
        worker that can't take messages back, and when the agent took it first or the worker didn't answer in
        WITHDRAW_SECONDS."""
        server = await self._owner(task_id)
        tasks = _tasks(server)
        async with self._inboxes:
            await _check_takes_messages(server, tasks, task_id)
            kept = await _withdrawable(server, tasks, task_id, message_id)
            await asyncio.to_thread(tasks.add_message, task_id, {"kind": "withdraw", "id": message_id})
        await _wake(tasks, task_id)
        found = await withdrawal(tasks, task_id, message_id, WITHDRAW_SECONDS)
        if found is None:
            raise AgentTaskError(
                said(
                    "{agent_name} didn't answer in time: the message may still reach it.", agent_name=server.agent_name
                )
            )
        if not found:
            raise AgentTaskError(said("{agent_name} already took that message.", agent_name=server.agent_name))
        return kept

    async def interrupt(self, task_id: str) -> None:
        """Stops the step a running task is taking; it then waits for the user's next message. Raises
        AgentTaskError as `message` does."""
        await self._tell(task_id, {"kind": "interrupt"})

    async def context(self, agent: str, conversation: str, folder: str) -> Context | None:
        """How full the agent's context is in the conversation's session in `folder`, as its latest task last said,
        while it runs too. None before it says, when its worker doesn't, or for an agent that's gone."""
        server = self._agents.get(agent)
        if server is None:
            return None
        tasks, where = _tasks(server), str(Path(folder).expanduser())
        last = await asyncio.to_thread(_sessions(server).last, conversation, where, tasks)
        return await asyncio.to_thread(tasks.context, last.id) if last else None

    async def working_in(self, agent: str, conversation: str, folder: str) -> str:
        """The id of the task running for the conversation in `folder`; "" when none is."""
        last = await self.last_in(agent, conversation, folder)
        return last.task.id if last is not None and last.status == "running" else ""

    async def last_in(self, agent: str, conversation: str, folder: str) -> TaskState | None:
        """The state of the conversation's latest task in `folder`, without its steps; None before there's one. Raises
        AgentTaskError for an unknown agent."""
        server = self._agent(agent)
        tasks = _tasks(server)
        last = await asyncio.to_thread(_sessions(server).last, conversation, folder, tasks)
        return await asyncio.to_thread(tasks.state, last.id, 0) if last else None

    async def converse(
        self, agent: str, conversation: str, folder: str, message: str, report: Report, measured: Measured
    ) -> str:
        """Answers `message` in `folder`, continuing what was said in this conversation there, and returns
        the reply. `report` gets each step as the worker writes it, and a `user` step for each message sent
        to the task that it ended without taking, however it ended, so the conversation keeps what the user
        sent; `measured` hears each time the agent says how full its context is now (`context`). After a task
        that's done they're answered next, in the same session. Cancelling stops the task. Raises
        AgentTaskError when it can't start or ends without a reply."""
        server, where = self._agent(agent), str(_existing_folder(folder))
        task = await self._next_in_conversation(server, conversation, where, message)
        while True:
            state, left = await self._answered(_tasks(server), task.id, report, measured)
            if state.status != "done" or not left:
                return _reply(state)
            task = await self._next_in_conversation(server, conversation, where, "\n\n".join(m["text"] for m in left))

    async def _answered(
        self, tasks: TaskStore, task_id: str, report: Report, measured: Measured
    ) -> tuple[TaskState, list[dict[str, Any]]]:
        """The task's state once it ends, and the messages it ended without taking; stopping the wait stops
        the task, and the steps it wrote that weren't read yet and its untaken messages are reported all the same."""
        followed = _Followed(_as_sent(tasks, task_id, report))
        self._followed[task_id] = report
        try:
            state = await until_ended(tasks, task_id, followed, measured)
        except BaseException:
            await _stop(tasks, task_id)
            await followed.rest(tasks, task_id)
            await self._untaken(tasks, task_id, report, answered_next=False)
            raise
        else:
            return state, await self._untaken(tasks, task_id, report, answered_next=state.status == "done")
        finally:
            self._followed.pop(task_id, None)

    async def _untaken(
        self, tasks: TaskStore, task_id: str, report: Report, answered_next: bool
    ) -> list[dict[str, Any]]:
        """Once the task has ended: read under the lock `_tell` writes under, after which no message reaches it. Those
        its worker never passed on are reported as `user` steps, waiting unless they're `answered_next` in the same
        run; the others already were."""
        async with self._inboxes:
            left = await asyncio.to_thread(tasks.untaken, task_id)
        for untaken in left:
            if not untaken.passed_on:
                await report(sent.user_step(untaken.message, untaken.id, waiting=not answered_next))
        return [untaken.message for untaken in left]

    async def take_waiting(self, agent: str, conversation: str, folder: str) -> list[dict[str, Any]]:
        """The messages sent to the conversation's last task in `folder` that its agent hadn't taken when it ended,
        oldest first, as written in its inbox (sent.py), for the agent to get next: once, so a run that fails before
        it starts a task of its own doesn't send them again. [] while it runs, or for an agent that's gone."""
        server = self._agents.get(agent)
        if server is None:
            return []
        tasks, where = _tasks(server), str(Path(folder).expanduser())
        last = await asyncio.to_thread(_sessions(server).last, conversation, where, tasks)
        if last is None or (await asyncio.to_thread(tasks.state, last.id, 0)).status == "running":
            return []
        return await self._take_untaken(tasks, last.id)

    async def take_untaken(self, task_id: str) -> list[dict[str, Any]]:
        """The messages sent to a task that its agent hadn't taken when it ended, oldest first, as written in its inbox
        (sent.py), for the agent to get next: once. [] while it runs. Raises AgentTaskError for an unknown task."""
        tasks = _tasks(await self._owner(task_id))
        if (await asyncio.to_thread(tasks.state, task_id, 0)).status == "running":
            return []
        return await self._take_untaken(tasks, task_id)

    async def _take_untaken(self, tasks: TaskStore, task_id: str) -> list[dict[str, Any]]:
        async with self._inboxes:
            if await asyncio.to_thread(tasks.sent_on, task_id):
                return []
            left = await asyncio.to_thread(tasks.untaken, task_id)
            await asyncio.to_thread(tasks.mark_sent_on, task_id)
        return [untaken.message for untaken in left]

    async def steps(self, task_id: str) -> list[str]:
        """Every step the task wrote, oldest first, without the words streamed before their whole block, a `user`
        step as the user sent it (sent.py). Raises AgentTaskError for an unknown task."""
        tasks = _tasks(await self._owner(task_id))
        lines = await asyncio.to_thread(tasks.progress_after, task_id, 0)
        return [await _shown_as_sent(tasks, task_id, line) for line in lines if not streamed(line)]

    async def not_passed_on(self, task_id: str) -> list[tuple[str, dict[str, Any]]]:
        """The messages sent to a running task that its worker hasn't passed on to the agent yet, oldest first, by id:
        no step shows them yet. Raises AgentTaskError for an unknown task."""
        tasks = _tasks(await self._owner(task_id))
        left = await asyncio.to_thread(tasks.untaken, task_id)
        return [(untaken.id, untaken.message) for untaken in left if not untaken.passed_on]

    async def takes_messages(self, task_id: str) -> bool:
        """Its worker takes messages while it works (docs/agent-plugins.md). Raises AgentTaskError for an unknown
        task."""
        tasks = _tasks(await self._owner(task_id))
        return await asyncio.to_thread(tasks.takes_messages, task_id)

    async def _tell(self, task_id: str, message: dict[str, Any]) -> str:
        """The check that it runs and the write are one step for `_untaken`: a task that ends in between still
        has the message among those it didn't take, which its conversation answers next. A message shows in the run
        following the task before its worker is woken, so before the worker's own step for it."""
        server = await self._owner(task_id)
        tasks = _tasks(server)
        async with self._inboxes:
            await _check_takes_messages(server, tasks, task_id)
            message_id = await asyncio.to_thread(tasks.add_message, task_id, message)
            if message.get("kind") == "message" and (report := self._followed.get(task_id)) is not None:
                await report(sent.user_step(message, message_id, waiting=True))
        await _wake(tasks, task_id)
        return message_id

    async def _next_in_conversation(self, server: McpServer, conversation: str, folder: str, message: str) -> Task:
        tasks, sessions = _tasks(server), _sessions(server)
        previous = await asyncio.to_thread(sessions.last, conversation, folder, tasks)
        if previous is not None and (await asyncio.to_thread(tasks.state, previous.id, 0)).status == "running":
            raise AgentTaskError(said("Still working on the previous message. Wait for it, or stop it first."))
        session, follows = (previous.session, previous.id) if previous else ("", "")
        variables = await self._variables(folder)
        task = await asyncio.to_thread(tasks.create, folder, message, session, follows)
        await asyncio.to_thread(tasks.mark_conversation, task.id, conversation)
        await self._launch(server, tasks, task, variables)
        await asyncio.to_thread(sessions.record, conversation, folder, task)
        return task

    async def _variables(self, folder: str) -> dict[str, str]:
        """What a plugin keeps for tasks in the folder (core/mcp/task_environment.py), read before the task is
        recorded, so one that can't start leaves nothing behind."""
        try:
            return await self._folder_variables.of(folder)
        except TaskEnvironmentError as e:
            raise AgentTaskError(message(e)) from e

    async def _launch(self, server: McpServer, tasks: TaskStore, task: Task, variables: dict[str, str]) -> None:
        """The worker runs with the plugin's env, keys and data key, its login (core/mcp/logins.py), the time zone and
        the uploads folder, in the plugin's folder, from its own environment; `variables`, the task's folder's, go over
        them."""
        own = await data_key.with_key(self._store, self._secrets, await keys.fill(self._store, self._secrets, server))
        filled = user.with_user(logins.with_login(own, self._shared()))
        try:
            await self._environments.ensure(server.name, server.agent_worker)
        except McpServerError as e:
            raise AgentTaskError(message(e)) from e
        # The files the user sends the agent are saved there (core/agent/messaging.py::_to_agent): an agent that
        # checks the paths it opens is let into it.
        shared = {"TZ": settings.timezone, UPLOADS_ENV: str(uploads.absolute(""))}
        env = get_default_environment() | shared | filled.env | variables
        code = folders.code(server.name)
        command = [server.agent_worker, *server.agent_args]
        await asyncio.to_thread(workers.start, command, tasks.folder(task.id), env, code if code.is_dir() else None)

    async def _session_to_continue(self, server: McpServer, task_id: str) -> str:
        found = await self.state(task_id)
        if found.agent.server != server.name:
            raise AgentTaskError(
                said("Task {task_id} is {name}'s: follow it up with {name}.", task_id=task_id, name=found.agent.name)
            )
        if found.state.status == "running":
            raise AgentTaskError(
                said("Task {task_id} is still running. Wait for it or stop it before following up.", task_id=task_id)
            )
        return found.state.task.session

    async def _owner(self, task_id: str) -> McpServer:
        for server in self._agents.values():
            if await asyncio.to_thread(_tasks(server).has, task_id):
                return server
        raise AgentTaskError(said("No task {task_id}. list_tasks shows the latest ones.", task_id=task_id))

    async def _recent(self, server: McpServer) -> list[FoundTask]:
        tasks = _tasks(server)
        recent = await asyncio.to_thread(tasks.recent)
        states = [await asyncio.to_thread(tasks.state, t.id, 0) for t in recent]
        return [FoundTask(_coding_agent(server), state) for state in states]

    def _agent(self, name: str) -> McpServer:
        server = self._agents.get(name)
        if server is None:
            installed = ", ".join(self._agents) or "none"
            raise AgentTaskError(
                said("No coding agent {name!r}. Installed: {installed}.", name=name, installed=installed)
            )
        return server


def _coding_agent(server: McpServer) -> CodingAgent:
    return CodingAgent(server.name, server.agent_name, server.agent_command)


def _tasks(server: McpServer) -> TaskStore:
    return TaskStore(folders.data(server.name) / "tasks")


def _sessions(server: McpServer) -> Sessions:
    return Sessions(folders.data(server.name) / "conversations")


def _existing_folder(path: str) -> Path:
    folder = Path(path).expanduser()
    if not folder.is_absolute() or not folder.is_dir():
        raise AgentTaskError(said("{path} isn't an existing folder. Give an absolute path.", path=path))
    return folder


async def _withdrawable(server: McpServer, tasks: TaskStore, task_id: str, message_id: str) -> dict[str, Any]:
    """The message, while the agent hasn't got to it and the worker takes messages back."""
    kept = await asyncio.to_thread(tasks.message, task_id, message_id)
    if kept is None or kept.get("kind") != "message":
        raise AgentTaskError(said("No message {message_id} was sent to that task.", message_id=message_id))
    if not await asyncio.to_thread(tasks.withdraws, task_id):
        raise AgentTaskError(
            said(
                "{agent_name} can't take a message back once it's sent. Update its plugin in Plugins.",
                agent_name=server.agent_name,
            )
        )
    if await asyncio.to_thread(tasks.withdrawal, task_id, message_id) is not None:
        raise AgentTaskError(said("{agent_name} already took that message.", agent_name=server.agent_name))
    return kept


async def _check_takes_messages(server: McpServer, tasks: TaskStore, task_id: str) -> None:
    if (await asyncio.to_thread(tasks.state, task_id, 0)).status != "running":
        raise AgentTaskError(said("{agent_name} has already finished that task.", agent_name=server.agent_name))
    if not await asyncio.to_thread(tasks.takes_messages, task_id):
        raise AgentTaskError(
            said(
                "{agent_name} can't take messages while it works. Wait for it to finish.",
                agent_name=server.agent_name,
            )
        )


async def _wake(tasks: TaskStore, task_id: str) -> None:
    if (pid := await asyncio.to_thread(tasks.pid, task_id)) is not None:
        await asyncio.to_thread(workers.wake, pid)


async def _stop(tasks: TaskStore, task_id: str) -> None:
    await asyncio.to_thread(tasks.mark_stopped, task_id)
    if (pid := await asyncio.to_thread(tasks.pid, task_id)) is not None:
        await asyncio.to_thread(workers.stop, pid)


async def _end(tasks: TaskStore, task_id: str) -> None:
    """Stops the task if it runs, and returns once its worker is gone."""
    if (await asyncio.to_thread(tasks.state, task_id, 0)).status != "running":
        return
    await asyncio.to_thread(tasks.mark_stopped, task_id)
    if (pid := await asyncio.to_thread(tasks.pid, task_id)) is not None:
        await asyncio.to_thread(workers.end, pid)


def _as_sent(tasks: TaskStore, task_id: str, report: Report) -> Report:
    """`report` with each `user` step showing what the user sent, as they sent it (sent.py)."""

    async def reported(step: str) -> None:
        await report(await _shown_as_sent(tasks, task_id, step))

    return reported


async def _shown_as_sent(tasks: TaskStore, task_id: str, step: str) -> str:
    if message_id := sent.message_id(step):
        return sent.as_sent(step, await asyncio.to_thread(tasks.message, task_id, message_id))
    return step


class _Followed:
    """`report`, counting the progress lines it got, so once the task is stopped the ones written since are read
    from its log (`rest`): the user's messages it passed on just before are among them. A line counts once it's
    reported, so one the stop cut short is reported again."""

    def __init__(self, report: Report) -> None:
        self._report = report
        self._seen = 0

    async def __call__(self, line: str) -> None:
        await self._report(line)
        self._seen += 1

    async def rest(self, tasks: TaskStore, task_id: str) -> None:
        for line in await asyncio.to_thread(tasks.progress_after, task_id, self._seen):
            await self(line)


def _reply(state: TaskState) -> str:
    if state.outcome is not None and state.outcome.ok:
        return state.outcome.text
    if lost(state):
        raise AgentTaskError(said("The agent's worker ended without a reply: the computer restarted or it was killed."))
    raise AgentTaskError(state.outcome.text if state.outcome else f"The task was {state.status}.")
