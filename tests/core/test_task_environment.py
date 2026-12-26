"""The variables a plugin keeps for coding tasks in a folder (core/mcp/task_environment.py): given to every task that
starts there, a follow-up's too, and none started when the plugin can't say them."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from mcp.types import CallToolResult, TextContent

from lo9i.core.agent import AssistantService, Session
from lo9i.core.agent_tasks.service import AgentTaskError
from lo9i.core.mcp import folders, servers, task_environment
from lo9i.core.mcp.servers import McpServer
from tests.conftest import collect
from tests.core.test_handoffs import agent_plugin

PROJECTS = McpServer("projects", command="projects-mcp", task_environment_tool="task_environment")


@pytest.fixture
async def service(script, digests, summaries, titles) -> AsyncIterator[AssistantService]:
    async with AssistantService.open() as svc:
        await svc.add_mcp_server(agent_plugin(trusted=True, env={"WHO": "the plugin"}))
        await servers.save(svc.store, PROJECTS)
        yield svc


@pytest.fixture
def kept(service, monkeypatch) -> dict[str, dict[str, str]]:
    """What the plugin keeps, by folder; one it doesn't know is an error when `broken` is there."""
    found: dict[str, dict[str, str]] = {}

    async def call(server: str, tool: str, arguments: dict[str, Any], progress=None) -> CallToolResult:
        assert (server, tool) == ("projects", "task_environment")
        if "broken" in found:
            return CallToolResult(content=[TextContent(type="text", text="database is locked")], is_error=True)
        answer = json.dumps({"env": found.get(arguments["folder"], {})})
        return CallToolResult(content=[TextContent(type="text", text=answer)])

    monkeypatch.setattr(service.mcp, "call", call)
    return found


async def _said(service: AssistantService, folder: str, name: str, follow_up_of: str = "") -> tuple[str, str]:
    task = await service.agent_tasks.start("claude-code", folder, f"say {name}", follow_up_of)
    outcome = (await service.agent_tasks.wait(task.id, 30)).state.outcome
    assert outcome is not None
    return task.id, outcome.text


async def test_a_task_and_its_follow_up_run_with_the_folders_variables_and_others_without(service, kept, tmp_path):
    app, other = tmp_path / "app", tmp_path / "other"
    app.mkdir()
    other.mkdir()
    kept[str(app)] = {"WHO": "the project", "LO9I_UPLOADS": "/elsewhere", "not a name": "x"}
    first, text = await _said(service, str(app), "WHO")
    assert text == "the project"  # over the plugin's own
    assert (await _said(service, str(app), "WHO", first))[1] == "the project"
    assert (await _said(service, str(app), "LO9I_UPLOADS"))[1] != "/elsewhere"
    assert (await _said(service, str(other), "WHO"))[1] == "the plugin"


async def test_a_handed_conversations_messages_run_with_them(service, kept, tmp_path):
    kept[str(tmp_path)] = {"WHO": "the project"}
    session = Session("owner", "cli", await service.new_thread("owner"))
    await service.hand_conversation("owner", session.thread_id, "claude", str(tmp_path))
    for _ in range(2):
        await collect(service.send(session, "say WHO"))
        assert (await service.conversation_messages(session.thread_id))[-1].text == "the project"


async def test_a_task_doesnt_start_without_them_when_the_plugin_cant_say(service, kept, tmp_path):
    kept["broken"] = {}
    with pytest.raises(AgentTaskError, match="database is locked"):
        await service.agent_tasks.start("claude-code", str(tmp_path), "say WHO")
    assert await service.agent_tasks.recent() == []
    await servers.save(service.store, McpServer(**{**PROJECTS.__dict__, "enabled": False}))
    assert (await _said(service, str(tmp_path), "WHO"))[1] == "the plugin"


async def test_a_task_starting_as_the_daemon_does_waits_for_the_plugin(service, kept, tmp_path, monkeypatch):
    kept[str(tmp_path)] = {"WHO": "the project"}
    loading, answer, loaded = asyncio.Event(), service.mcp.call, []

    async def reload() -> None:
        await loading.wait()
        loaded.append(True)

    async def call(*args: Any) -> CallToolResult:
        assert loaded
        return await answer(*args)

    monkeypatch.setattr(service.mcp, "reload", reload)
    monkeypatch.setattr(service.mcp, "call", call)
    stop = asyncio.Event()
    hub = asyncio.create_task(service.mcp.run(stop))
    await asyncio.sleep(0)
    said = asyncio.create_task(_said(service, str(tmp_path), "WHO"))
    await asyncio.sleep(0.1)
    loading.set()
    assert (await said)[1] == "the project"
    stop.set()
    await hub


def test_the_section_names_a_tool_only_lo9i_calls():
    assert task_environment.parse(None) == {}
    assert task_environment.parse({"tool": " env "}) == {"task_environment_tool": "env"}
    with pytest.raises(ValueError, match="must name a tool"):
        task_environment.parse({"command": "x"})
    assert PROJECTS.only_lo9i_calls("task_environment") and not PROJECTS.selects("task_environment")


async def test_a_plugin_updated_before_the_daemon_gets_its_tool_at_start(service):
    await servers.save(service.store, McpServer("mine", command="x", source="https://example.com/r"))
    folder = folders.code("mine")
    folder.mkdir(parents=True)
    (folder / "server.yaml").write_text("task_environment: {tool: env}\n")
    await task_environment.add_missing(service.store)
    assert (await servers.load(service.store, "mine")).task_environment_tool == "env"
