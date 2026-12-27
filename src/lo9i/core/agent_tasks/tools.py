"""The tools that hand coding tasks to the installed agents and follow them. They're offered only while an
agent plugin is installed, with the agents named in their descriptions, so they come with the MCP tools:
frozen per epoch, and a new epoch when the agents change (core/graph.py). Starting and stopping a task
change the user's code and spend their plan, so the user approves them unless the plugin is trusted. A task
started in a conversation shows beside it (beside.py), which stays the assistant's. A task's end is told to the
conversation that started it (ends.py), unless these tools showed it first. restart_daemon comes with them, for
applying the code an agent changed in lo9i itself: it waits for the runs in progress, so it never cuts a reply off."""

from pathlib import Path
from typing import Annotated, Any

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, InjectedToolCallId, StructuredTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.config import get_stream_writer
from langgraph.runtime import get_runtime
from langgraph.store.base import BaseStore
from pydantic import BaseModel, Field

from lo9i.core import subagent_steps, untrusted
from lo9i.core.agent_tasks.beside import TasksBeside
from lo9i.core.agent_tasks.pending_restart import queue_note, restart_note
from lo9i.core.agent_tasks.records import TaskState, lost
from lo9i.core.agent_tasks.reports import TaskReports
from lo9i.core.agent_tasks.service import MAX_WAIT_SECONDS, AgentTaskError, AgentTasks, FoundTask
from lo9i.core.agent_tasks.steps import kept_within, line, within_call
from lo9i.core.agent_tasks.waiting import Report
from lo9i.core.background import current_origin, short
from lo9i.core.config import settings
from lo9i.core.context import Context
from lo9i.core.conversation import queued
from lo9i.core.ending import EndingState
from lo9i.core.subagent_steps import SubagentAnswer
from lo9i.core.tools import summary as summaries
from lo9i.core.tools.approval import ask
from lo9i.core.tools.registry import free
from lo9i.core.tools.side import moved_out_of_inbox
from lo9i.core.tools.summary import SUMMARY, Summary, first_sentence, summarized, summary

# A task's tab, or the conversation it moves to from the inbox, is titled with the start of the task when the call
# names none.
_TITLE = 60
# Results longer than this are cut in tool output; the whole text stays in the task's result.json.
_MAX_RESULT = 20_000

_START = (
    "Hand a coding task to a coding agent, which works on it on its own in that repository: it reads code, "
    "edits files and runs commands without asking. It runs in the background and survives restarts; this "
    "returns its id at once. It starts with nothing of this conversation, so the task must say everything: "
    "the goal, the files or area, constraints, how to check the work, and what to report. For work on lo9i itself or "
    "its plugins, use the working-on-lo9i skill first: the task must say to read lo9i's docs/index.md (give its "
    "full path) before starting and to reuse what exists. In a conversation the "
    "user watches the agent work in a panel beside it and can write to the agent there, while this conversation "
    "stays yours: keep answering the user here meanwhile. When it ends, its end comes to this conversation and you "
    "tell the user what came of it; task_status follows it sooner (wait_seconds to wait for it). Continue its work "
    "with follow_up_of. In the inbox, the task moves to a new conversation handed to the agent."
)


class _Start(BaseModel):
    agent: Annotated[str, Field(description="The coding agent, by the name this tool's description lists")]
    title: Annotated[str, Field(description="A few words naming the task, for its tab or conversation")] = ""
    repository: Annotated[str, Field(description="Absolute path of the repository or folder to work in")]
    task: Annotated[str, Field(description="The whole brief: goal, constraints, how to check it, what to report")]
    follow_up_of: Annotated[
        str, Field(description="An earlier task's id, to continue its session with what it already knows")
    ] = ""


class _Status(BaseModel):
    task_id: str
    tool_call_id: Annotated[str, InjectedToolCallId]
    wait_seconds: Annotated[
        int, Field(ge=0, le=MAX_WAIT_SECONDS, description="Wait up to this long for it to finish; 0 answers now")
    ] = 0


class _Stop(BaseModel):
    task_id: str


class _Nothing(BaseModel):
    pass


class _Restart(BaseModel):
    purpose: Annotated[
        str,
        Field(
            description="One short sentence, in the user's language, saying what the restart loads and why: the "
            "task whose changes it applies, for example. Shown to the user when they're asked to approve it"
        ),
    ] = ""


class AgentTools:
    """The task tools while an agent is installed; none otherwise."""

    def __init__(
        self, tasks: AgentTasks, reports: TaskReports, beside: TasksBeside, ending: EndingState, store: BaseStore
    ) -> None:
        """`ending`: a restart or stop of lo9i that's pending, which holds back the messages queued in conversations,
        which list_tasks says."""
        self._tasks = tasks
        self._tools: dict[str, BaseTool] = {tool.name: tool for tool in _build(tasks, reports, beside, ending, store)}

    def definitions(self) -> list[dict[str, Any]]:
        if not self._tasks.agents():
            return []
        return [self._definition(tool) for _, tool in sorted(self._tools.items())]

    def tool(self, name: str) -> BaseTool | None:
        return self._tools.get(name) if self._tasks.agents() else None

    def offers(self, name: str) -> bool:
        """It's one of the task tools, whether or not an agent is installed now."""
        return name in self._tools

    def _definition(self, tool: BaseTool) -> dict[str, Any]:
        definition = convert_to_openai_tool(tool)
        if tool.name == "start_task":
            agents = "; ".join(f"{a.server} ({a.name})" for a in self._tasks.agents())
            definition["function"]["description"] = f"{_START} Agents: {agents}."
        return definition


def _build(
    tasks: AgentTasks, reports: TaskReports, beside: TasksBeside, ending: EndingState, store: BaseStore
) -> list[BaseTool]:
    async def start_task(agent: str, repository: str, task: str, title: str = "", follow_up_of: str = "") -> str:
        found = next((a for a in tasks.agents() if a.server == agent), None)
        handoff = {"command": found.command, "folder": repository, "name": found.name} if found else None
        if handoff and await moved_out_of_inbox(title or short(task, _TITLE), task, handoff):
            return (
                f"Moved this task to a new conversation handed to {handoff['name']} in {repository}, which gets "
                "the task as its first message; the user is taken there. Say so in one short line; don't start it here."
            )
        arguments = {"agent": agent, "repository": repository, "task": task, "title": title}
        asked = start_summary(tasks, arguments | {"follow_up_of": follow_up_of})
        if rejection := _approve(tasks, agent, f"Start a task in {repository}", task, asked):
            return rejection
        try:
            started = await tasks.start(agent, repository, task, follow_up_of)
        except AgentTaskError as e:
            return str(e)
        if (origin := current_origin()) is None:
            return f"Started task {started.id} in {repository}."
        await reports.expect(started.id, origin)
        await beside.started(origin, started, agent, title or short(task, _TITLE))
        return _started(started.id, repository, get_runtime(Context).context.unattended)

    async def task_status(task_id: str, tool_call_id: str, wait_seconds: int = 0) -> str | ToolMessage:
        """A task's state: running, done, failed or stopped, its latest steps, and its result once it ends."""
        shown: list[str] = []
        try:
            async with reports.reading(task_id):
                found = await (
                    tasks.wait(task_id, wait_seconds, _shown_within(tool_call_id, shown))
                    if wait_seconds
                    else tasks.state(task_id)
                )
                if found.state.status != "running":
                    await reports.seen(task_id, current_origin())
        except AgentTaskError as e:
            return str(e)
        return _with_steps(render(found), shown, tool_call_id)

    async def list_tasks() -> str:
        """The coding agents' latest tasks, newest first, with their state; a restart of lo9i that's pending, and the
        messages waiting in the queue, which aren't sent until it's done."""
        listed = "\n".join(_summary(found) for found in await tasks.recent()) or "No tasks yet."
        return "\n\n".join(part for part in [*await _waiting(ending, store), listed] if part)

    async def stop_task(task_id: str) -> str:
        """Stop a running task, and every command it started. What it already changed stays."""
        try:
            found = await tasks.state(task_id)
        except AgentTaskError as e:
            return str(e)
        if found.state.status != "running":
            return f"Task {task_id} isn't running: it's {found.state.status}."
        asked = _stop_summary(task_id, found.agent.name, found.state.task.prompt)
        if rejection := _approve(tasks, found.agent.server, f"Stop task {task_id}", found.state.task.prompt, asked):
            return rejection
        async with reports.reading(task_id):
            await tasks.stop(task_id)
            await reports.seen(task_id, current_origin())
        return f"Stopped task {task_id}. Check the repository for what it changed before it stopped."

    async def restart_daemon(purpose: str = "") -> str:
        """Restart lo9i once no run is in progress (this reply's included), so merged code or a rebuilt web app
        takes effect. Says how many runs it waits for. `purpose` is only shown to the user when they're asked."""
        if (asked := ending.current()) is not None:
            return await restart_note(asked, store, *_where())
        waiting = ending.restart("the assistant")
        if waiting is None:
            return "lo9i can't restart itself here: it isn't running as the daemon."
        return f"Restart asked for: it goes ahead once the {waiting} run(s) in progress end, this reply's included."

    return [
        summarized(lambda arguments: start_summary(tasks, arguments))(
            StructuredTool.from_function(coroutine=start_task, description=_START, args_schema=_Start)
        ),
        free(StructuredTool.from_function(coroutine=task_status, args_schema=_Status)),
        free(StructuredTool.from_function(coroutine=list_tasks, args_schema=_Nothing)),
        summarized(lambda arguments: _stop_summary(str(arguments.get("task_id") or "")))(
            StructuredTool.from_function(coroutine=stop_task, args_schema=_Stop)
        ),
        summarized(restart_summary)(StructuredTool.from_function(coroutine=restart_daemon, args_schema=_Restart)),
    ]


def restart_summary(arguments: dict[str, Any]) -> Summary:
    """A restart of lo9i, which the apps title and describe in their words, with what it's for when the model said."""
    return summary("restart_daemon", [], purpose=arguments.get("purpose"))


def _where() -> tuple[str, str]:
    """The user and the conversation the tool runs in ("" outside one)."""
    origin = current_origin()
    return (origin.user_id, origin.thread_id) if origin else (settings.owner_id, "")


async def _waiting(ending: EndingState, store: BaseStore) -> list[str]:
    """A restart or stop that's pending and the messages queued meanwhile, for the assistant."""
    user_id, here = _where()
    asked = ending.current()
    restart = await restart_note(asked, store, user_id, here) if asked else ""
    return [restart, await queue_note(await queued.waiting(store, user_id), store, user_id, here)]


def _started(task_id: str, repository: str, unattended: bool) -> str:
    if unattended:
        return f"Started task {task_id} in {repository}. The user is notified when it ends."
    return (
        f"Started task {task_id} in {repository}. The user watches the agent work in a panel beside this "
        "conversation and can write to it there; this conversation stays yours meanwhile. Its end comes here, and "
        "you then tell the user what came of it. Say so in one short line."
    )


def _shown_within(call_id: str, shown: list[str]) -> Report:
    """While task_status waits, the apps show the task's steps inside its call; each is noted in `shown`."""
    write = get_stream_writer()

    async def _report(message: str) -> None:
        shown.append(message)
        for event in within_call(message, call_id):
            write(event)

    return _report


def _with_steps(text: str, shown: list[str], call_id: str) -> str | ToolMessage:
    """The result, with the steps shown inside the call kept beside it, so history shows them again."""
    if not (steps := kept_within(shown)):
        return text
    return subagent_steps.result(SubagentAnswer(text, steps), call_id, "task_status")


def start_summary(tasks: AgentTasks, arguments: dict[str, Any]) -> Summary:
    """A task to start in plain words: the agent by its name, the folder it works in, its title and what it's about
    (its first sentence); the task it continues, when it does."""
    agent = str(arguments.get("agent") or "")
    name = next((a.name for a in tasks.agents() if a.server == agent), agent)
    repository = str(arguments.get("repository") or "")
    lines = [
        summaries.line("where", Path(repository).name or repository),
        summaries.line("title", arguments.get("title")),
    ]
    lines += [
        summaries.line("continues", arguments.get("follow_up_of")),
        summaries.line("what", first_sentence(str(arguments.get("task") or ""))),
    ]
    return summary("start_task", lines, name)


def _stop_summary(task_id: str, agent: str = "", prompt: str = "") -> Summary:
    lines = [summaries.line("task", task_id), summaries.line("what", first_sentence(prompt))]
    return summary("stop_task", lines, agent)


def _approve(tasks: AgentTasks, agent: str, action: str, brief: str, asked: Summary) -> str | None:
    """None when the plugin is trusted or the user approves; otherwise why not, for the model."""
    if tasks.trusted(agent):
        return None
    request = {
        "tool": agent,
        "command": f"{action}:\n\n{brief}",
        "reason": f"{agent} edits files and runs commands",
        SUMMARY: asked,
    }
    return ask(request, get_runtime(Context).context)


def render(found: FoundTask) -> str:
    task = found.state.task
    lines = [_summary(found), f"Repository: {task.repository}", f"Asked: {_short(task.prompt, 500)}"]
    if task.follow_up_of:
        lines.append(f"Follows up on: {task.follow_up_of}")
    # What the agent did and says is marked as data (core/untrusted.py): it read pages and files on its own. It
    # doesn't taint the run: the task is lo9i's own, and the user follows it.
    agent = found.agent.name
    if steps := [text for step in found.state.progress if (text := line(step))]:
        lines += ["", "Latest steps:", untrusted.wrap("\n".join(f"- {text}" for text in steps), agent, taints=False)]
    lines += ["", *_ending(found.state, agent)]
    return "\n".join(lines).rstrip()


def _ending(state: TaskState, agent: str) -> list[str]:
    outcome = state.outcome
    if lost(state):
        return ["Its worker ended without a result: the computer restarted or the process was killed."]
    if outcome is None:
        return [] if state.status == "stopped" else ["Still working."]
    cost = [f"Cost: ${outcome.cost_usd:.2f}"] if outcome.cost_usd is not None else []
    follow = f'To continue this work, call start_task with follow_up_of="{state.task.id}".'
    said = untrusted.wrap(_short(outcome.text, _MAX_RESULT), agent, taints=False)
    return ["Result:" if outcome.ok else "Failed:", said, *cost, "", follow]


def _summary(found: FoundTask) -> str:
    task, status = found.state.task, found.state.status
    where = f"started {task.started_at}, in {task.repository}"
    return f"{task.id} ({found.agent.name}): {status}, {where}: {_short(task.prompt, 80)}"


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + " […]"
