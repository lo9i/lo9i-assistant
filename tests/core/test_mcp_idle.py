"""Local MCP servers stop while idle and start again on the next call (core/mcp/on_demand.py): what holds one, a call
that comes as it stops, and the servers that are kept alive. One test runs real processes."""

import asyncio
import contextlib
import os
import sys
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import pytest
from langgraph.store.memory import InMemoryStore
from mcp import Client
from mcp.server import MCPServer
from mcp.types import CallToolResult, TextContent

from lo9i.core.agent import ServerValues
from lo9i.core.bus import EventBus
from lo9i.core.config import Settings, settings
from lo9i.core.health import HealthLog
from lo9i.core.mcp import servers
from lo9i.core.mcp.connection import McpConnection, list_tools, open_client
from lo9i.core.mcp.hub import McpHub
from lo9i.core.mcp.media import ToolMedia
from lo9i.core.mcp.oauth import McpAuth
from lo9i.core.mcp.on_demand import OnDemand
from lo9i.core.mcp.servers import McpServer
from tests.core.test_repositories import URL, _problems, _write, repo  # noqa: F401 (a fixture)
from tests.core.test_speech import FakeTranscriber

_IDLE = 0.2
_PID_SERVER = """
import os
from mcp.server import MCPServer
server = MCPServer("pids")
@server.tool()
def pid() -> str:
    return str(os.getpid())
server.run()
"""


class _Opens:
    """A client factory for an in-process server, counting its starts; it takes `closing` seconds to stop."""

    def __init__(self, closing: float = 0) -> None:
        self.count = 0
        self.closing = asyncio.Event()
        self._closing_seconds = closing
        self._server = MCPServer("notes")

        @self._server.tool()
        async def work(seconds: float) -> str:
            await asyncio.sleep(seconds)
            return "worked"

    @asynccontextmanager
    async def __call__(self, server, on_message, auth, extensions=(), in_flight=None) -> AsyncIterator[Client]:
        self.count += 1
        async with Client(self._server, message_handler=on_message, extensions=extensions) as client:
            yield client
            self.closing.set()
            await asyncio.sleep(self._closing_seconds)


async def _until(condition: Callable[[], object]) -> None:
    async with asyncio.timeout(20):
        while not condition():
            await asyncio.sleep(0.01)


@asynccontextmanager
async def _connection(opens: _Opens) -> AsyncIterator[McpConnection]:
    async def save(tools) -> None:
        pass

    async with opens(None, None, None) as client:
        tools = await list_tools(client)
    opens.count = 0
    opens.closing.clear()
    connection = McpConnection(
        McpServer(name="notes", command="notes-server"),
        lambda: None,
        HealthLog(InMemoryStore(), EventBus()),
        opens,  # pyright: ignore[reportArgumentType] (a context manager giving a client, as `async with` takes)
        on_demand=OnDemand(tools, save, idle_seconds=_IDLE),
    )
    stop = asyncio.Event()
    running = asyncio.create_task(connection.run(stop))
    try:
        yield connection
    finally:
        stop.set()
        await running


@asynccontextmanager
async def _hub(service, factory=open_client) -> AsyncIterator[McpHub]:
    health = HealthLog(service.store, EventBus())
    media, auth = ToolMedia(FakeTranscriber(), service.store), McpAuth(service.store, service.secrets)
    hub = McpHub(service.store, EventBus(), health, media, auth, service.secrets, factory)
    stop = asyncio.Event()
    running = asyncio.create_task(hub.run(stop))
    try:
        yield hub
    finally:
        stop.set()
        await running


def _text(result: CallToolResult) -> str:
    [block] = result.content
    assert isinstance(block, TextContent)
    return block.text


def _alive(pid: int) -> bool:
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, 0)
        return True
    return False


def test_a_server_is_idle_after_ten_minutes_by_default():
    assert Settings.model_fields["mcp_idle_minutes"].default == 10


async def test_an_idle_servers_process_ends_its_tools_stay_and_the_next_call_starts_another(
    service, monkeypatch, tmp_path
):
    monkeypatch.setattr(settings, "mcp_idle_minutes", 0.5 / 60)
    script = tmp_path / "pids.py"
    script.write_text(_PID_SERVER)
    await servers.save(service.store, McpServer("pids", command=sys.executable, args=[str(script)]))
    async with _hub(service) as hub:
        await _until(lambda: hub.state("pids")[0] == "connected")
        first = int(_text(await hub.call("pids", "pid", {})))
        assert _alive(first)
        await _until(lambda: hub.state("pids")[0] == "idle")
        assert not _alive(first)
        assert hub.tool("mcp__pids__pid") is not None and hub.definitions(["pids"])
        second = int(_text(await hub.call("pids", "pid", {})))
        assert second != first and hub.state("pids")[0] == "connected"


async def test_a_call_longer_than_the_idle_time_isnt_cut():
    opens = _Opens()
    async with _connection(opens) as connection:
        assert _text(await connection.call("work", {"seconds": _IDLE * 3})) == "worked"
        assert opens.count == 1 and connection.state.status == "connected"
        await _until(lambda: connection.state.status == "idle")


async def test_a_call_while_the_server_is_stopping_starts_it_again():
    opens = _Opens(closing=0.3)
    async with _connection(opens) as connection:
        await connection.call("work", {"seconds": 0})
        await opens.closing.wait()
        assert connection.state.status == "connected"  # it's still stopping
        assert _text(await connection.call("work", {"seconds": 0})) == "worked"
        assert opens.count == 2


async def test_a_call_just_as_the_idle_time_ends_keeps_the_server():
    async def save(tools) -> None:
        pass

    on_demand = OnDemand([], save, idle_seconds=0)
    await on_demand.idle()
    assert not on_demand.wanted
    with on_demand.using():
        assert on_demand.wanted  # what the connection checks before it stops the server


async def test_the_idle_time_counts_from_the_end_of_the_last_call():
    async def save(tools) -> None:
        pass

    on_demand = OnDemand([], save, idle_seconds=0.4)
    await on_demand.learned([])
    idle = asyncio.create_task(on_demand.idle())
    with on_demand.using():
        await asyncio.sleep(0.5)
    ended = time.monotonic()
    await idle
    assert 0.35 < time.monotonic() - ended < 0.7


@pytest.mark.parametrize(
    "server",
    [McpServer("notes", command="notes-server", keep_alive=True), McpServer("notes", url="https://notes.example.com")],
    ids=["keep_alive", "remote"],
)
async def test_a_server_kept_alive_and_a_remote_one_arent_stopped(service, monkeypatch, server):
    monkeypatch.setattr(settings, "mcp_idle_minutes", 0.05 / 60)
    opens = _Opens()
    await servers.save(service.store, server)
    async with _hub(service, opens) as hub:
        await _until(lambda: hub.state("notes")[0] == "connected")
        await hub.call("notes", "work", {"seconds": 0})
        await asyncio.sleep(0.4)
        assert hub.state("notes")[0] == "connected" and opens.count == 1


_KEPT = """
description: Listens
format: 10
command: listener-mcp
keep_alive: true
"""


async def test_keep_alive_needs_format_10_and_is_kept_on_the_install(service, repo):  # noqa: F811
    _write(repo / "other" / "general" / "old", {"server.yaml": _KEPT.replace("format: 10", "format: 9")})
    _write(repo / "other" / "general" / "loose", {"server.yaml": _KEPT.replace("true", "sometimes")})
    _write(
        repo / "other" / "general" / "far",
        {"server.yaml": _KEPT.replace("command: listener-mcp", "url: https://far.example.com/mcp")},
    )
    _write(repo / "other" / "general" / "listener", {"server.yaml": _KEPT})
    problems = await _problems(service)
    assert "it keeps its server running (keep_alive:), which needs format: 10" in problems
    assert "its keep_alive must be true or false" in problems
    assert "its keep_alive is for an MCP server that runs on this computer (command)" in problems
    await service.install_from_repository(URL, [], [ServerValues("listener")])
    assert (await servers.load(service.store, "listener")).keep_alive
