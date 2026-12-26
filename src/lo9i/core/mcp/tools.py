"""MCP tools as LangChain tools: approval on untrusted servers and for the tools a plugin says ask first, each
request saying what the call does (described.py), a retry only where it's safe, what the server asks during a
call answered by the user or the model (answers.py),
and results cleaned and cut to size. Images and audio in results are saved, not put in the checkpoint
(core/mcp/media.py). The tools lo9i adds for a server's resources and prompts (listings.py) run the same way."""

import json
from collections.abc import Mapping
from typing import Any, Literal

from langchain_core.tools import BaseTool
from langgraph.runtime import get_runtime
from mcp.shared.exceptions import MCPError
from mcp.types import (
    AudioContent,
    CallToolResult,
    ContentBlock,
    EmbeddedResource,
    ImageContent,
    ResourceLink,
    TextContent,
    TextResourceContents,
)
from pydantic import ConfigDict, Field

from lo9i.core import own_pages, untrusted
from lo9i.core.attachments import Block, is_reference
from lo9i.core.background import current_origin
from lo9i.core.config import settings
from lo9i.core.context import Context
from lo9i.core.hidden_text import strip_hidden
from lo9i.core.mcp import listings
from lo9i.core.mcp.answers import RunAnswers
from lo9i.core.mcp.connection import ConnectionLostError, McpConnection, NotConnectedError
from lo9i.core.mcp.described import ASKS_FIRST, UNTRUSTED, described
from lo9i.core.mcp.media import ToolMedia
from lo9i.core.mcp.sampling import Sampler
from lo9i.core.mcp.servers import McpServer
from lo9i.core.tools.approval import ask
from lo9i.core.tools.summary import details

_RECONNECT_SECONDS = 30

# The result's content (its text, and the transcripts of its audio), and references to its images.
Output = tuple[str | list[Block], list[Block]]


class McpTool(BaseTool):
    """One tool of a connected server, under the name the model sees (mcp__<server>__<tool>)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    # References to images go in the tool message's artifact (core/attachments.py loads them).
    response_format: Literal["content", "content_and_artifact"] = "content_and_artifact"
    connection: McpConnection = Field(exclude=True)
    media: ToolMedia = Field(exclude=True)
    # Writes what the server asks the model for (sampling.py); None where nothing may.
    sampler: Sampler | None = Field(default=None, exclude=True)
    remote_name: str
    # Annotations are hints a server could lie about: on an untrusted server, a false read-only
    # claim can at most skip approval for that tool.
    read_only: bool = False
    # The arguments a call may give and still only read (hub.py::read_only_with): setup without any only shows
    # it. None where the tool alone says whether it reads.
    read_only_with: frozenset[str] | None = None
    trusted: bool = False
    # Its plugin asks for approval before each call, trusted or not (McpServer.approve).
    asks_first: bool = False

    def _run(self, *args: Any, **kwargs: Any) -> Output:
        raise NotImplementedError("MCP tools only run async.")

    async def _arun(self, **arguments: Any) -> Output:
        rejection = self._approve(arguments)
        if rejection:
            return rejection, []
        return _as_data(await self._call(arguments), self.connection.server, self.name, self.remote_name)

    def asks_when_tainted(self, arguments: dict[str, Any]) -> bool:
        """A run that read content from outside asks before a call that changes things (core/untrusted.py), unless
        the call asks anyway."""
        return not self._reads_only(arguments) and self._approval_reason(arguments) is None

    def sends_out(self, arguments: dict[str, Any]) -> bool:
        """Its server may pass on any text it's given (core/tainted.py), unless it opens a page of this computer or
        the call asks anyway."""
        if self._approval_reason(arguments) is not None:
            return False
        if own_pages.opens_local(self.connection.server.name, self.remote_name, arguments):
            return False
        return _gives_text(arguments, self.args_schema)

    def _approve(self, arguments: dict[str, Any]) -> str | None:
        reason = self._approval_reason(arguments)
        if reason is None:
            return None
        server = self.connection.server.name
        request = {
            "tool": self.name,
            "command": details(arguments),
            "reason": reason,
            "call": described(self, server, self.remote_name, arguments, ASKS_FIRST if self.asks_first else UNTRUSTED),
        }
        return ask(request, get_runtime(Context).context)

    def _approval_reason(self, arguments: dict[str, Any]) -> str | None:
        server = self.connection.server.name
        if self.asks_first:
            return f"{server} asks for approval each time this tool runs"
        if self.trusted or self._reads_only(arguments):
            return None
        return f"{server} isn't a trusted MCP server and this tool can change things"

    def _reads_only(self, arguments: dict[str, Any]) -> bool:
        """An argument given as null counts as left out, as a tool's optional arguments take it."""
        if self.read_only or self.read_only_with is None:
            return self.read_only
        return {name for name, value in arguments.items() if value is not None} <= self.read_only_with

    async def _call(self, arguments: dict[str, Any]) -> Output:
        server = self.connection.server.name
        try:
            return await self._output(await self._call_once(arguments))
        except MCPError as e:
            return f"Error from {server}: {e}", []
        except NotConnectedError as e:
            return f"{server} isn't connected: {e}", []
        except ConnectionLostError as e:
            return await self._after_lost(arguments, str(e))

    async def _after_lost(self, arguments: dict[str, Any], error: str) -> Output:
        """Only a read-only call is safe to repeat: a write may already have happened."""
        server = self.connection.server.name
        if not self._reads_only(arguments):
            uncertain = (
                f"Outcome uncertain: the connection to {server} dropped during the call ({error}). "
                "Check whether it took effect before calling it again."
            )
            return uncertain, []
        if not await self.connection.reconnected(_RECONNECT_SECONDS):
            return f"{server} is unreachable: {error}", []
        try:
            return await self._output(await self._call_once(arguments))
        except (MCPError, NotConnectedError, ConnectionLostError) as e:
            return f"Error from {server}: {e}", []

    async def _call_once(self, arguments: dict[str, Any]) -> CallToolResult:
        """The call names its conversation, for background work it starts (core/mcp/background.py)."""
        asker = run_answers(self.connection.server, self.sampler)
        return await self.connection.call(self.remote_name, arguments, origin=current_origin(), asker=asker)

    async def _output(self, result: CallToolResult) -> Output:
        media = [block for block in result.content if isinstance(block, ImageContent | AudioContent)]
        blocks = [await self.media.block(block, self.name) for block in media]
        references = [block for block in blocks if is_reference(block)]
        return _content(render(result), [block for block in blocks if not is_reference(block)]), references


def render(result: CallToolResult) -> str:
    """The text the model gets for a tool result. Images and audio are left to `ToolMedia`."""
    parts = [_block_text(block) for block in result.content if not isinstance(block, ImageContent | AudioContent)]
    if not parts and result.structured_content is not None:
        parts = [json.dumps(result.structured_content, ensure_ascii=False)]
    text = _truncate(strip_hidden("\n".join(parts)))
    return f"Error: {text}" if result.is_error else text


def _block_text(block: ContentBlock) -> str:
    if isinstance(block, TextContent):
        return block.text
    if isinstance(block, EmbeddedResource):
        resource = block.resource
        return resource.text if isinstance(resource, TextResourceContents) else f"[file {resource.uri} not shown]"
    if isinstance(block, ResourceLink):
        return f"[resource {block.uri}]"
    return f"[{block.type} not shown]"


def _truncate(text: str) -> str:
    limit = settings.mcp_max_output
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[cut: {len(text) - limit} more characters]"


def _as_data(output: Output, server: McpServer, tool: str, remote_name: str) -> Output:
    """An untrusted server's result, its errors included, or one of a tool its plugin says returns outside content,
    is data from outside (core/untrusted.py). What the browser read in lo9i's own pages is marked, but doesn't taint."""
    content, references = output
    if not server.returns_outside(remote_name):
        return output
    own = server.trusted and own_pages.read_only_own(server.name, remote_name, content)
    return untrusted.wrap_blocks(content, tool, taints=not own), references


def _gives_text(arguments: Mapping[str, Any], schema: Any) -> bool:
    """Whether a call gives its server words of the model's: any text but one of those its schema lists."""
    fields = schema.get("properties", {}) if isinstance(schema, dict) else {}
    return any(_free_text(value, fields.get(name)) for name, value in arguments.items())


def _free_text(value: Any, field: Any) -> bool:
    if value is None or isinstance(value, bool | int | float):
        return False
    return not (isinstance(field, dict) and value in field.get("enum", []))


def _content(text: str, transcripts: list[Block]) -> str | list[Block]:
    """The result's text, followed by the transcripts of its audio."""
    if not transcripts:
        return text
    return [*([{"type": "text", "text": text}] if text else []), *transcripts]


class McpListingTool(BaseTool):
    """One of the tools lo9i adds for a server's resources and prompts (listings.py), under the name the model
    sees. They only read."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    response_format: Literal["content", "content_and_artifact"] = "content_and_artifact"
    connection: McpConnection = Field(exclude=True)
    media: ToolMedia = Field(exclude=True)
    sampler: Sampler | None = Field(default=None, exclude=True)
    remote_name: str
    read_only: bool = True

    def _run(self, *args: Any, **kwargs: Any) -> Output:
        raise NotImplementedError("MCP tools only run async.")

    async def _arun(self, **arguments: Any) -> Output:
        return _as_data(await self._listing(arguments), self.connection.server, self.name, self.remote_name)

    def asks_when_tainted(self, arguments: dict[str, Any]) -> bool:
        """They only read."""
        return False

    def sends_out(self, arguments: dict[str, Any]) -> bool:
        """A resource's address or a prompt's arguments go to the server."""
        return _gives_text(arguments, self.args_schema)

    async def _listing(self, arguments: dict[str, Any]) -> Output:
        server = self.connection.server.name
        try:
            return await self._listed(arguments)
        except MCPError as e:
            return f"Error from {server}: {e}", []
        except (NotConnectedError, ConnectionLostError) as e:
            return f"{server} isn't connected: {e}", []

    async def _listed(self, arguments: dict[str, Any]) -> Output:
        match self.remote_name:
            case listings.LIST_RESOURCES:
                return listings.resources_text(*await self.connection.list_resources()), []
            case listings.READ_RESOURCE:
                return await self._read(str(arguments.get("uri", "")))
            case listings.LIST_PROMPTS:
                return listings.prompts_text(await self.connection.list_prompts()), []
            case _:
                prompt = await self.connection.get_prompt(
                    str(arguments.get("name", "")), _arguments(arguments.get("arguments")), self._asker()
                )
                return listings.prompt_text(prompt), []

    async def _read(self, uri: str) -> Output:
        texts, media = listings.resource_parts(await self.connection.read_resource(uri, self._asker()))
        blocks = [await self.media.block(block, self.name) for block in media]
        references = [block for block in blocks if is_reference(block)]
        text = listings.cut("\n\n".join(texts))
        return _content(text, [block for block in blocks if not is_reference(block)]), references

    def _asker(self) -> RunAnswers | None:
        return run_answers(self.connection.server, self.sampler)


def run_answers(server: McpServer, sampler: Sampler | None) -> RunAnswers | None:
    """Who answers what the server asks during a call in this run; None outside a run, where nobody is asked."""
    runtime = get_runtime(Context)
    return RunAnswers(server, runtime.context, sampler) if runtime is not None else None


def _arguments(given: Any) -> dict[str, str]:
    return {str(k): str(v) for k, v in given.items()} if isinstance(given, dict) else {}
