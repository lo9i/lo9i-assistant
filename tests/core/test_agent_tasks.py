"""Coding tasks handed to an installed agent: the task tools come with the agent plugin, starting a task
asks the user unless the plugin is trusted, and a task is followed to its result."""

import asyncio
from collections.abc import AsyncIterator

import pytest

from lo9i.core import untrusted, uploads
from lo9i.core.agent import AssistantService, Session
from lo9i.core.agent_tasks.service import AgentTaskError
from lo9i.core.context import UNATTENDED_CHANNEL
from lo9i.core.conversation import queued
from lo9i.core.conversation.queued import Queued
from lo9i.core.events import ApprovalRequired, Dispatched, ToolFinished, ToolStarted
from lo9i.core.mcp import folders
from lo9i.core.plugin_loading import LOAD_TOOLS
from lo9i.daemon.shutdown import Ending, Shutdown
from tests.conftest import collect
from tests.core.test_handoffs import agent_plugin

_TOOLS = ["list_tasks", "restart_daemon", "start_task", "stop_task", "task_status"]


@pytest.fixture
async def service(script, digests, summaries, titles) -> AsyncIterator[AssistantService]:
    async with AssistantService.open() as svc:
        yield svc


async def side(service: AssistantService, channel: str = "cli") -> Session:
    """A conversation of its own: in the inbox, start_task moves the task to a new one."""
    return Session("owner", channel, await service.new_thread("owner"))


async def _call(service: AssistantService, name: str, **args) -> str:
    """Calls a task tool outside a run, as the tool node would."""
    tool = service._plugin_tools.tool(name)
    assert tool is not None
    return (await tool.ainvoke({"type": "tool_call", "id": "call-1", "name": name, "args": args})).text


def _offered(service: AssistantService) -> list[str]:
    """What an epoch offers besides load_tools, which the assistant's own groups bring anyway."""
    return [d["function"]["name"] for d in service._plugin_tools.definitions(()) if d["function"]["name"] != LOAD_TOOLS]


async def test_the_task_tools_come_with_an_agent_plugin_and_name_its_agents(service):
    assert _offered(service) == []
    await service.add_mcp_server(agent_plugin())
    assert _offered(service) == _TOOLS
    start = next(d for d in service._plugin_tools.definitions(()) if d["function"]["name"] == "start_task")
    assert start["function"]["description"].endswith("Agents: claude-code (Claude Code).")
    assert service._plugin_tools.read_only_definitions() == []  # subagents don't start tasks
    await service.remove_mcp_server("claude-code")
    assert _offered(service) == [] and "no coding agent plugin" in service._plugin_tools.unavailable("start_task")


async def test_in_a_scheduled_run_a_task_starts_in_the_background_and_is_followed_to_its_result(
    service, script, tmp_path
):
    await service.add_mcp_server(agent_plugin(trusted=True))
    script.call("start_task", agent="claude-code", repository=str(tmp_path), task="finish").reply("Started it.")
    events = await collect(service.send(Session("owner", UNATTENDED_CHANNEL, "job:fix:1"), "fix the tests"))
    started = next(e for e in events if isinstance(e, ToolFinished))
    assert started.output.startswith("Started task ")
    task_id = started.output.split()[2]
    found = await service.agent_tasks.wait(task_id, 30)
    assert found.state.status == "done" and found.state.outcome.text == f"Done in {tmp_path}: finish"
    assert [f.state.task.id for f in await service.agent_tasks.recent()] == [task_id]


async def test_in_a_side_conversation_the_task_runs_beside_it_and_the_conversation_stays_the_assistants(
    service, script, tmp_path
):
    await service.add_mcp_server(agent_plugin(trusted=True))
    script.call("start_task", agent="claude-code", repository=str(tmp_path), task="finish").reply("On it.")
    session = await side(service, "web")
    events = await collect(service.send(session, "fix the tests with claude"))
    assert not any(isinstance(e, ApprovalRequired) for e in events)
    assert next(e for e in events if isinstance(e, ToolFinished)).output.startswith("Started task ")
    assert await service.conversation_agent("owner", session.thread_id) is None
    [started] = await service.agent_tasks.recent()
    assert started.state.task.prompt == "finish"
    [beside] = await service.task_sessions("owner", session.thread_id)
    assert (beside.id, beside.title) == (started.state.task.session, "finish")


async def test_while_a_restart_is_pending_a_task_beside_a_conversation_starts_at_once(service, script, tmp_path):
    """Its worker outlives the daemon, so the restart needn't wait for it, nor it for the restart."""
    await service.add_mcp_server(agent_plugin(trusted=True))
    service.ending.asked("restart", "web (device Mac)")
    script.call("start_task", agent="claude-code", repository=str(tmp_path), task="finish").reply("ok")
    session = await side(service, "web")
    events = await collect(service.send(session, "fix the tests with claude"))
    assert next(e for e in events if isinstance(e, ToolFinished)).output.startswith("Started task ")
    assert await service.queued_threads("owner") == []


async def test_starting_a_task_with_an_untrusted_agent_asks_first(service, script, tmp_path):
    await service.add_mcp_server(agent_plugin())
    script.call("start_task", agent="claude-code", repository=str(tmp_path), task="finish").reply("ok")
    session = await side(service)
    asked = next(e for e in await collect(service.send(session, "go")) if isinstance(e, ApprovalRequired))
    assert asked.request["command"].startswith(f"Start a task in {tmp_path}")
    await collect(service.resume(session, {asked.interrupt_id: {"approved": False, "reason": ""}}))
    assert await service.agent_tasks.recent() == []
    assert await service.task_sessions("owner", session.thread_id) == []


async def test_status_shows_steps_and_stop_stops_a_running_task(service, tmp_path):
    await service.add_mcp_server(agent_plugin(trusted=True))
    tasks = service.agent_tasks
    done = await tasks.start("claude-code", str(tmp_path), "show your steps")
    await tasks.wait(done.id, 30)
    status = await _call(service, "task_status", task_id=done.id)
    assert "- Read: README.md\n- Ran: pytest" in untrusted.shown(status) and "Result:" in status
    assert untrusted.holds(status)  # what the agent did and says is marked as data
    assert not untrusted.taints(status)
    running = await tasks.start("claude-code", str(tmp_path), "sleep")
    pid = folders.data("claude-code") / "tasks" / running.id / "pid"
    for _ in range(200):
        if pid.exists():
            break
        await asyncio.sleep(0.02)
    assert (await tasks.stop(running.id)).state.status == "stopped"
    assert "isn't running" in await _call(service, "stop_task", task_id=running.id)
    listed = await _call(service, "list_tasks")
    assert listed.index(running.id) < listed.index(done.id) and "(Claude Code)" in listed


async def test_list_tasks_says_a_restart_is_pending_and_what_waits_in_the_queue_for_it(service):
    await service.add_mcp_server(agent_plugin(trusted=True))
    assert await _call(service, "list_tasks") == "No tasks yet."
    await queued.add(service.store, "owner", "owner:fix", Queued("web", "finish the tests", brief="Claude Code"))
    service.ending.asked("restart", "web (device Mac)")
    listed = await _call(service, "list_tasks")
    assert listed.startswith("A restart of lo9i is pending, asked by web (device Mac) at ")
    assert "about to go ahead. Until it happens, messages queued in conversations aren't sent" in listed
    assert "Messages waiting in the queue:\n- owner:fix: a task for Claude Code: finish the tests" in listed
    assert listed.endswith("No tasks yet.")


async def test_the_worker_is_told_where_the_files_sent_to_it_are(service, tmp_path, isolated_settings):
    await service.add_mcp_server(agent_plugin(trusted=True))
    task = await service.agent_tasks.start("claude-code", str(tmp_path), "where are uploads")
    found = await service.agent_tasks.wait(task.id, 30)
    assert found.state.outcome.text == str(uploads.absolute(""))
    assert found.state.outcome.text.startswith(str(isolated_settings))


async def test_unknown_agents_folders_and_tasks_are_said_so(service, tmp_path):
    await service.add_mcp_server(agent_plugin(trusted=True))
    with pytest.raises(AgentTaskError, match="No coding agent 'codex'"):
        await service.agent_tasks.start("codex", str(tmp_path), "finish")
    with pytest.raises(AgentTaskError, match="isn't an existing folder"):
        await service.agent_tasks.start("claude-code", "relative", "finish")
    assert "No task nope" in await _call(service, "task_status", task_id="nope")


async def test_in_the_inbox_a_task_moves_to_a_new_conversation_handed_to_its_agent(service, script, tmp_path):
    await service.add_mcp_server(agent_plugin(trusted=True))
    script.call("start_task", agent="claude-code", repository=str(tmp_path), task="finish", title="Fix the tests")
    script.reply("Moved it.")
    session = await service.session("owner", "web")
    events = await collect(service.send(session, "fix the tests"))
    assert not any(isinstance(e, ApprovalRequired) for e in events)
    assert next(e for e in events if isinstance(e, ToolFinished)).output.startswith("Moved this task")
    moved = next(e for e in events if isinstance(e, Dispatched))
    assert (moved.thread_id, moved.title, moved.text, moved.brief) == ("", "Fix the tests", "finish", "Claude Code")
    assert await service.agent_tasks.recent() == []
    new = Session("owner", "web", await service.new_thread("owner"))
    await collect(service.send_dispatched(new, moved.id))
    handoff = await service.conversation_agent("owner", new.thread_id)
    assert handoff is not None and handoff.folder == str(tmp_path)
    first = (await service.conversation_messages(new.thread_id))[0]
    assert (first.role, first.text, first.agent) == ("brief", "finish", "Claude Code")


async def test_a_task_whose_folder_went_away_goes_to_the_assistant_instead(service, script, tmp_path):
    await service.add_mcp_server(agent_plugin(trusted=True))
    folder = tmp_path / "project"
    folder.mkdir()
    script.call("start_task", agent="claude-code", repository=str(folder), task="finish").reply("Moved it.")
    events = await collect(service.send(await service.session("owner", "web"), "fix the tests"))
    moved = next(e for e in events if isinstance(e, Dispatched))
    folder.rmdir()
    script.reply("I'll look at it myself.")
    new = Session("owner", "web", await service.new_thread("owner"))
    events = await collect(service.send_dispatched(new, moved.id))
    assert "The assistant takes the task instead." in events[0].message
    assert await service.conversation_agent("owner", new.thread_id) is None


async def test_waiting_for_a_task_shows_its_steps_inside_the_call(service, script, tmp_path):
    await service.add_mcp_server(agent_plugin(trusted=True))
    task = await service.agent_tasks.start("claude-code", str(tmp_path), "show your steps")
    script.call("task_status", task_id=task.id, wait_seconds=30).reply("Done.")
    events = await collect(service.send(await side(service), "how is it going?"))
    call = next(e for e in events if isinstance(e, ToolStarted) and e.name == "task_status")
    inside = [e.name for e in events if isinstance(e, ToolStarted) and e.within == call.id]
    assert inside == ["Read: README.md", "Ran: pytest"]


async def test_the_steps_a_waiting_task_status_showed_show_again_after_a_reload(service, script, tmp_path):
    await service.add_mcp_server(agent_plugin(trusted=True))
    task = await service.agent_tasks.start("claude-code", str(tmp_path), "show your steps")
    script.call("task_status", task_id=task.id, wait_seconds=30).reply("Done.")
    session = await side(service)
    await collect(service.send(session, "how is it going?"))
    call = next(m for m in await service.conversation_messages(session.thread_id) if m.role == "tool")
    assert (call.text, call.detail) == ("task_status", task.id)
    assert [step.name for step in call.steps] == ["Read: README.md", "Ran: pytest"]
    assert f"{task.id} (Claude Code): done" in call.output


def test_an_agents_worker_needs_format_3_and_libraries_arent_installed(tmp_path):
    from lo9i.core.mcp import install
    from lo9i.core.repositories.errors import RepositoryError

    folder = tmp_path / "assistant" / "agents" / "claude-code"
    folder.mkdir(parents=True)
    agent = "agent: {command: claude, name: Claude Code, worker: '{bin}/claude-code-worker'}\n"
    for yaml_text, problem in (
        (f"format: 2\n{agent}", "needs format: 3"),
        (f"format: 3\nlibraries: [agent-tasks]\n{agent}", "libraries"),
    ):
        (folder / "server.yaml").write_text(yaml_text)
        with pytest.raises(RepositoryError, match=problem):
            install._candidate(tmp_path, folder, "claude-code")
    (folder / "server.yaml").write_text(f"format: 3\n{agent}")
    found = install._candidate(tmp_path, folder, "claude-code")
    assert found is not None and found.template.agent_worker == "{bin}/claude-code-worker"


async def test_the_libraries_plugins_used_to_share_are_removed_when_the_service_opens(
    script, digests, summaries, titles, isolated_settings
):
    libraries = isolated_settings / "lib"
    (libraries / "agent-tasks").mkdir(parents=True)
    (libraries / "agent-tasks" / "pyproject.toml").write_text("[project]\nname = 'agent-tasks'\n")
    async with AssistantService.open():
        assert not libraries.exists()
    async with AssistantService.open():
        assert not libraries.exists()


def test_a_worker_that_writes_its_result_and_exits_between_two_reads_isnt_lost(tmp_path, monkeypatch):
    """A worker writes its result just before it exits: the state is read again after the worker is found gone,
    so one read just before the result was written doesn't call a task that ended well lost."""
    import json

    from lo9i.core.agent_tasks import records
    from lo9i.core.agent_tasks.records import TaskStore

    tasks = TaskStore(tmp_path)
    task = tasks.create(str(tmp_path), "fix it")
    (tasks.folder(task.id) / "pid").write_text("1")

    def finishes_meanwhile(command: int) -> str:
        (tasks.folder(task.id) / "result.json").write_text(json.dumps({"ok": True, "text": "Fixed."}))
        return ""  # gone by the time it's asked about

    monkeypatch.setattr(records, "_command_of", finishes_meanwhile)
    state = tasks.state(task.id)
    assert (state.status, state.outcome and state.outcome.text) == ("done", "Fixed.")
    assert not records.lost(state)


@pytest.mark.parametrize("written", ["{not json", '{"tokens": 5}', '{"tokens": "many", "window": 10}', "[1, 2]"])
def test_a_context_the_worker_wrote_that_cant_be_read_counts_as_none(tmp_path, caplog, written):
    from lo9i.core.agent_tasks.records import Context, TaskStore

    tasks = TaskStore(tmp_path)
    first = tasks.create(str(tmp_path), "fix it")
    (tasks.folder(first.id) / "context.json").write_text('{"tokens": 61000, "window": 200000}')
    follow_up = tasks.create(str(tmp_path), "and this", follow_up_of=first.id)
    (tasks.folder(follow_up.id) / "context.json").write_text(written)
    assert tasks.context(follow_up.id) == Context(61_000, 200_000)  # as if it wrote none: the one before
    assert "context.json" in caplog.text


class _Manager:
    """Started by hand: nothing to do before a stop."""

    def stop_refusal(self) -> str | None:
        return None

    def stop_note(self) -> str | None:
        return None

    async def before_stop(self) -> str | None:
        return None

    async def stop(self, stop: asyncio.Event) -> None:
        stop.set()


async def test_restart_daemon_asks_for_a_restart_that_waits_for_the_reply_calling_it(service, script):
    await service.add_mcp_server(agent_plugin(trusted=True))
    stop = asyncio.Event()
    shutdown = Shutdown(service, stop, _Manager(), recorded=service.ending)
    service.ending.restarts_with(lambda by: shutdown.request(Ending.RESTART, by))
    script.call("restart_daemon").reply("Restarting once this reply ends.")
    events = await collect(service.send(await side(service, "web"), "restart yourself"))
    called = next(e for e in events if isinstance(e, ToolFinished)).output
    assert called == "Restart asked for: it goes ahead once the 1 run(s) in progress end, this reply's included."
    await asyncio.wait_for(stop.wait(), 5)
    assert shutdown.ending is Ending.RESTART
    assert (await _call(service, "restart_daemon")).startswith("A restart of lo9i is pending, asked by the assistant")


async def test_restart_daemon_outside_the_daemon_says_it_cant(service):
    await service.add_mcp_server(agent_plugin(trusted=True))
    assert "isn't running as the daemon" in await _call(service, "restart_daemon")
