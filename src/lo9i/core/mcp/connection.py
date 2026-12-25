"""One connection to an MCP server, kept open while the daemon runs and reopened when it drops. A local
server runs on demand instead (core/mcp/on_demand.py): started by a call, stopped when idle, unless its plugin
asks to keep it alive.

The SDK's client must be opened and closed in the same task, so each connection lives in its own
task (`run`); calls from tools use the open session. What the server asks while it handles a call (a form for the
user, text from the model) is answered in the call's task (asking.py).
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx2
from langgraph.errors import GraphBubbleUp
from mcp import Client, StdioServerParameters
from mcp.client.extension import ClientExtension
from mcp.client.session import IncomingMessage, MessageHandlerFnT
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.dispatcher import ProgressFnT
from mcp.shared.exceptions import MCPError
from mcp.types import (
    CallToolResult,
    GetPromptResult,
    Implementation,
    InputResponses,
    Prompt,
    ReadResourceResult,
    Resource,
    ResourceTemplate,
    TextContent,
    Tool,
    ToolListChangedNotification,
)

from lo9i.core.background import Origin
from lo9i.core.config import settings
from lo9i.core.health import HealthLog
from lo9i.core.i18n import message, said
from lo9i.core.mcp import listings
from lo9i.core.mcp.asking import Asker, InFlight, answering, rounds
from lo9i.core.mcp.background import BackgroundWork, WorkFinished, WorkStarted, origin_meta
from lo9i.core.mcp.oauth import McpAuth, SignInNeededError, needs_sign_in
from lo9i.core.mcp.on_demand import OnDemand
from lo9i.core.mcp.servers import McpServer
from lo9i.core.waiting import first

logger = logging.getLogger(__name__)

_FIRST_RETRY_SECONDS = 30
_MAX_RETRY_SECONDS = 600
_CONNECT_SECONDS = 60
# How long a call waits for a server it started: connecting, and maybe rebuilding its environment first.
_START_SECONDS = 180
_HTTP_TIMEOUT = httpx2.Timeout(30, read=300)


class NotConnectedError(Exception):
    """The server isn't connected, so nothing was sent."""


class ConnectionLostError(Exception):
    """The server went away during a call; whether the call took effect is unknown."""


@dataclass
class ConnectionState:
    status: str = "connecting"  # connecting, connected, failed, needs_sign_in, idle (on demand, stopped)
    error: str = ""
    # The tools it offers now: those it listed when connected; on demand, those it had last time otherwise.
    tools: list[Tool] = field(default_factory=list)


ClientFactory = Callable[
    [McpServer, MessageHandlerFnT, httpx2.Auth | None, Sequence[ClientExtension], InFlight | None], Client
]
# A request made again with the server's questions answered, until it's answered itself (asking.py).
_Send = Callable[[Client, InputResponses | None, str | None], Awaitable[object]]
# Gets the server's report that background work it did finished (core/mcp/background.py).
WorkFinishedFn = Callable[[McpServer, WorkFinished], Awaitable[None]]
# Gets its report that some started.
WorkStartedFn = Callable[[McpServer, WorkStarted], Awaitable[None]]


def open_client(
    server: McpServer,
    on_message: MessageHandlerFnT,
    auth: httpx2.Auth | None = None,
    extensions: Sequence[ClientExtension] = (),
    in_flight: InFlight | None = None,
) -> Client:
    """A client for the server's transport; `auth` signs a remote server's requests. Stdio servers
    get only a safe baseline of the daemon's environment (the SDK's `get_default_environment`), the
    assistant's time zone, and their own env. With `in_flight`, it tells the server it answers forms and asks the
    model for text, and hands what a server on an older protocol asks during a call to that call (asking.py)."""
    target = (
        StdioServerParameters(command=server.command, args=server.args, env={"TZ": settings.timezone, **server.env})
        if server.command
        else _http_transport(server, auth)
    )
    info = Implementation(name="lo9i", version="1")
    asked = {"elicitation_callback": in_flight.elicit, "sampling_callback": in_flight.sample} if in_flight else {}
    return Client(target, message_handler=on_message, client_info=info, extensions=list(extensions), **asked)


@asynccontextmanager
async def _http_transport(server: McpServer, auth: httpx2.Auth | None) -> AsyncIterator:
    async with (
        httpx2.AsyncClient(headers=server.headers, timeout=_HTTP_TIMEOUT, auth=auth) as http,
        streamable_http_client(server.url, http_client=http) as streams,
    ):
        yield streams


class McpConnection:
    """Records its failures in `health`: failed connection attempts and failed calls. Only a call
    that works clears them, so a server that connects but breaks on every call still counts as failing.
    A server that asks to sign in isn't failing: it waits for the user, who signs in from the app. One
    whose sign-in stopped working is recorded as signed out, which alerts the user."""

    def __init__(
        self,
        server: McpServer,
        on_change: Callable[[], None],
        health: HealthLog,
        factory: ClientFactory = open_client,
        auth: McpAuth | None = None,
        prepare: Callable[[McpServer], Awaitable[None]] | None = None,
        on_demand: OnDemand | None = None,
        work_finished: WorkFinishedFn | None = None,
        called: Callable[[McpServer, str], None] | None = None,
        work_started: WorkStartedFn | None = None,
        disconnected: Callable[[McpServer], Awaitable[None]] | None = None,
    ) -> None:
        """`prepare` runs before every attempt to connect (core/mcp/environment.py rebuilds a lost environment).
        With `on_demand`, it runs only while calls use it or it has background work in progress.
        `work_finished` gets the server's reports that background work finished; `called`, each tool that a call
        ran without an error; `work_started`, its reports that background work started; `disconnected` is called
        each time an open connection closes."""
        self.server = server
        self._called = called
        self._work_finished = work_finished
        self._work_started = work_started
        self._disconnected = disconnected
        self._prepare = prepare
        self._on_demand = on_demand
        self.state = ConnectionState()
        self._on_change = on_change
        self._health = health
        self._factory = factory
        self._auth = auth
        self._client: Client | None = None
        self._in_flight = InFlight()
        self._lost = asyncio.Event()
        self._connected = asyncio.Event()
        self._tools_changed = asyncio.Event()
        # An attempt to connect failed: a call that started the server stops waiting for it.
        self._attempt_failed = asyncio.Event()

    async def run(self, stop: asyncio.Event) -> None:
        """Stay connected until `stop` is set. A dropped connection is reopened right away; a
        failed attempt is retried after a pause that doubles each time."""
        delay = _FIRST_RETRY_SECONDS
        while not stop.is_set():
            if self._on_demand is not None and not self._on_demand.wanted:
                await self._rest(self._on_demand, stop)
                continue
            try:
                await self._session(stop)
                delay = _FIRST_RETRY_SECONDS
            except Exception as e:
                if sign_in := needs_sign_in(e):
                    await self._wait_for_sign_in(sign_in, stop)
                    return
                await self._failed(e)
                if self._on_demand is not None:
                    # The next call tries again; nothing retries in the background.
                    self._on_demand.rest()
                    continue
                await _wait(stop, delay)
                delay = min(delay * 2, _MAX_RETRY_SECONDS)

    async def _rest(self, on_demand: OnDemand, stop: asyncio.Event) -> None:
        """Stopped until a call wants it. A failure stays shown until then."""
        if self.state.status != "failed":
            self._set(ConnectionState("idle", tools=on_demand.tools))
        await on_demand.until_wanted(stop)

    async def _failed(self, error: Exception) -> None:
        logger.warning("MCP server %s: %s", self.server.name, describe(error))
        self._set(ConnectionState("failed", describe(error), self._known_tools()))
        await self._health.failed("mcp", self.server.name, said("Couldn't connect: {error}", error=describe(error)))
        self._attempt_failed.set()

    async def _wait_for_sign_in(self, error: SignInNeededError, stop: asyncio.Event) -> None:
        """Until stopped: a sign-in restarts the connection (McpHub.restart)."""
        self._set(ConnectionState("needs_sign_in", message(error)))
        if error.lost:
            await self._health.signed_out(self.server.name, message(error))
        await stop.wait()

    async def call(
        self,
        tool: str,
        arguments: dict,
        progress: ProgressFnT | None = None,
        origin: Origin | None = None,
        asker: Asker | None = None,
    ) -> CallToolResult:
        """Raises MCPError for an error the server reported, NotConnectedError or ConnectionLostError.
        `progress` gets the progress notifications the server sends while the call runs. `origin`: the
        conversation the call is made in, which background work it starts is told to. `asker` answers what the
        server asks meanwhile; it may pause the run (GraphBubbleUp), which gives the call up."""

        def send(client: Client, responses: InputResponses | None, state: str | None):
            return client.session.call_tool(
                tool,
                arguments,
                progress_callback=progress,
                input_responses=responses,
                request_state=state,
                meta=origin_meta(origin),
                allow_input_required=True,
            )

        result: CallToolResult = await self._use(tool, send, asker)
        if result.is_error:
            await self._health.failed(
                "mcp", self.server.name, said("{tool}: {error}", tool=tool, error=_error_text(result))
            )
        else:
            await self._health.succeeded("mcp", self.server.name)
            if self._called is not None:
                self._called(self.server, tool)
        return result

    async def read_resource(self, uri: str, asker: Asker | None = None) -> ReadResourceResult:
        """Raises as `call` does."""

        def send(client: Client, responses: InputResponses | None, state: str | None):
            return client.session.read_resource(
                uri, input_responses=responses, request_state=state, allow_input_required=True
            )

        return await self._succeeded(await self._use(listings.READ_RESOURCE, send, asker))

    async def get_prompt(self, name: str, arguments: dict[str, str], asker: Asker | None = None) -> GetPromptResult:
        """Raises as `call` does."""

        def send(client: Client, responses: InputResponses | None, state: str | None):
            return client.session.get_prompt(
                name, arguments, input_responses=responses, request_state=state, allow_input_required=True
            )

        return await self._succeeded(await self._use(listings.GET_PROMPT, send, asker))

    async def list_resources(self) -> tuple[list[Resource], list[ResourceTemplate]]:
        """Its resources and resource templates. Raises as `call` does."""
        return await self._succeeded(await self._use(listings.LIST_RESOURCES, _resources, None))

    async def list_prompts(self) -> list[Prompt]:
        """Raises as `call` does."""
        return await self._succeeded(await self._use(listings.LIST_PROMPTS, _prompts, None))

    async def _succeeded[R](self, result: R) -> R:
        await self._health.succeeded("mcp", self.server.name)
        return result

    async def _use(self, what: str, send: _Send, asker: Asker | None) -> Any:
        """A failure is recorded under `what`; a pause for the user isn't one."""
        try:
            with self._on_demand.using() if self._on_demand else contextlib.nullcontext():
                await self._wake()
                return await self._sent(send, asker)
        except GraphBubbleUp:
            raise
        except Exception as e:
            await self._health.failed("mcp", self.server.name, said("{tool}: {error}", tool=what, error=describe(e)))
            raise

    async def _wake(self) -> None:
        """On demand and not running: the call wants it (OnDemand.using), so wait until it's started and connected.
        One still stopping (its status is still connected) starts again as soon as it has stopped."""
        if self._on_demand is None or self._client is not None:
            return
        if self.state.status != "needs_sign_in":
            self._attempt_failed.clear()
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(_START_SECONDS):
                    await first(self._connected.wait(), self._attempt_failed.wait())

    async def _sent(self, send: _Send, asker: Asker | None) -> Any:
        client = self._client
        if client is None:
            raise NotConnectedError(self.state.error or self.state.status)
        try:
            with self._in_flight.call() as call:
                return await answering(rounds(lambda r, s: send(client, r, s), asker), call, asker)
        except (MCPError, GraphBubbleUp):
            raise
        except Exception as e:
            self._lost.set()
            raise ConnectionLostError(describe(e)) from e

    async def reconnected(self, timeout: float) -> bool:
        """Wait until the connection is open again."""
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._connected.wait(), timeout)
        return self._connected.is_set()

    async def _session(self, stop: asyncio.Event) -> None:
        self._set(ConnectionState("connecting", tools=self._known_tools()))
        if self._prepare is not None:
            # Outside the connect timeout: rebuilding an environment can take minutes.
            await self._prepare(self.server)
        async with contextlib.AsyncExitStack() as stack:
            async with asyncio.timeout(_CONNECT_SECONDS):
                auth = self._auth.for_connection(self.server) if self._auth else None
                background = BackgroundWork(self._started_work, self._finished_work)
                client = await stack.enter_async_context(
                    self._factory(self.server, self._message, auth, [background], self._in_flight)
                )
                await self._open(client)
            try:
                await self._serve(client, stop)
            finally:
                self._close()
                if self._disconnected is not None:
                    await self._disconnected(self.server)

    async def _open(self, client: Client) -> None:
        tools = await offered(client)
        await self._health.signed_in(self.server.name)
        self._client = client
        self._lost.clear()
        self._connected.set()
        if self._on_demand is not None:
            await self._on_demand.learned(tools)
        self._set(ConnectionState("connected", tools=tools))

    async def _serve(self, client: Client, stop: asyncio.Event) -> None:
        """Until stopped or the connection drops, refresh the tools whenever the server says they changed."""
        while True:
            await first(stop.wait(), self._lost.wait(), self._tools_changed.wait(), self._idle())
            if stop.is_set() or self._lost.is_set():
                return
            # Nothing awaits between this and `_close`, so no call can start on a server about to stop.
            if self._on_demand is not None and not self._on_demand.wanted:
                logger.info("MCP server %s: stopped while idle; the next call starts it", self.server.name)
                return
            if self._tools_changed.is_set():
                self._tools_changed.clear()
                await self._refresh(client)

    async def _idle(self) -> None:
        """Returns when an on-demand server has been idle long enough to stop; never otherwise."""
        if self._on_demand is None:
            await asyncio.Event().wait()
        else:
            await self._on_demand.idle()

    def _known_tools(self) -> list[Tool]:
        return self._on_demand.tools if self._on_demand else []

    def _close(self) -> None:
        self._client = None
        self._connected.clear()
        if self._on_demand is not None:
            self._on_demand.stopped()

    async def _started_work(self, started: WorkStarted) -> None:
        if self._on_demand is not None:
            self._on_demand.started_work(started.work)
        if self._work_started is not None:
            await self._work_started(self.server, started)

    async def _finished_work(self, finished: WorkFinished) -> None:
        if self._on_demand is not None:
            self._on_demand.finished_work(finished.work)
        if self._work_finished is not None:
            await self._work_finished(self.server, finished)

    async def _message(self, message: IncomingMessage) -> None:
        # Handled in the connection's own task: a request sent from here would wait on the
        # loop that is delivering this message.
        if isinstance(message, ToolListChangedNotification):
            self._tools_changed.set()

    async def _refresh(self, client: Client) -> None:
        try:
            tools = await offered(client)
        except Exception as e:
            logger.warning("MCP server %s: couldn't refresh its tools: %s", self.server.name, describe(e))
            return
        if self._on_demand is not None:
            await self._on_demand.learned(tools)
        self._set(ConnectionState("connected", tools=tools))

    def _set(self, state: ConnectionState) -> None:
        self.state = state
        self._on_change()


async def offered(client: Client) -> list[Tool]:
    """Its tools, then those lo9i adds for what it has besides (listings.py): kept and listed as its tools are."""
    return [*await list_tools(client), *listings.added(client.server_capabilities)]


async def _resources(client: Client, responses: object, state: object) -> tuple[list[Resource], list[ResourceTemplate]]:
    return await listings.all_resources(client), await listings.all_templates(client)


async def _prompts(client: Client, responses: object, state: object) -> list[Prompt]:
    return await listings.all_prompts(client)


async def list_tools(client: Client) -> list[Tool]:
    tools: list[Tool] = []
    cursor: str | None = None
    while True:
        page = await client.list_tools(cursor=cursor, cache_mode="bypass")
        tools += page.tools
        cursor = page.next_cursor
        if not cursor:
            return tools


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), seconds)


def _error_text(result: CallToolResult) -> str:
    text = " ".join(block.text for block in result.content if isinstance(block, TextContent))
    return text or said("the tool reported an error")


def describe(error: BaseException) -> str:
    if isinstance(error, BaseExceptionGroup) and error.exceptions:
        return describe(error.exceptions[0])
    return message(error) or type(error).__name__
