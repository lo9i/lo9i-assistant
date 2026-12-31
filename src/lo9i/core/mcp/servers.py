"""MCP servers the user connected, one Store record each.

A server runs as a local command (stdio) or is reached at a URL (Streamable HTTP). A plugin
installed from a repository can instead, or also, be a chat channel (core/channels/): a process
the daemon runs that talks to it over HTTP; or offer email providers (core/integrations/email/),
running nothing. Its env values and headers are secrets: they are entered in a dialog, stay in the
daemon and never reach a client or the model. The user's ones (keys.py) are encrypted apart: a record
here keeps their names with empty values, so it's saved with keys.save.
"""

import fnmatch
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from langgraph.store.base import BaseStore

from lo9i.core.i18n import said

_NAMESPACE = ("mcp_servers",)
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")


class McpServerError(Exception):
    """A server's settings are invalid, or it doesn't exist. The text says which."""


@dataclass
class McpServer:
    name: str
    # Exactly one of command (stdio) and url (HTTP) is set.
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    # On an untrusted server, every tool not marked read-only needs approval.
    trusted: bool = False
    # Tool names or globs. When include is set, only those tools are used, and exclude is ignored.
    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    # Tool names or globs that ask the user each time, even on a trusted server: what its plugin declares
    # (`approve:` in its server.yaml), so an update replaces them. Such a tool never counts as read-only.
    approve: list[str] = field(default_factory=list)
    # Tool names or globs whose results hold text from outside the user (pages, mail, other people's messages), so
    # they're data even on a trusted server (`outside:` in its server.yaml, core/untrusted.py); an update replaces them.
    outside: list[str] = field(default_factory=list)
    # The agent gets tools to list and read the server's resources, and to list and get its prompts, when the
    # server has them (core/mcp/listings.py). Off until the user turns them on.
    resources: bool = False
    prompts: bool = False
    # The repository it was installed from (core/mcp/install.py); "" when added by hand.
    source: str = ""
    # A web page the server comes with, run as its own process with the server's env and shown in the
    # web app (core/mcp/pages.py). Only servers installed from a repository have one.
    page_command: str = ""
    page_args: list[str] = field(default_factory=list)
    # When its page is of use (core/mcp/page_shown.py): always, or only on a computer without a screen.
    page_shown: str = "always"
    # A chat channel the plugin is (core/channels/processes.py), and how to write for it, for the
    # system prompt. Only plugins installed from a repository have one.
    channel_command: str = ""
    channel_args: list[str] = field(default_factory=list)
    channel_style: str = ""
    # The version of the channel protocol its process speaks (core/channels/hub.py, PROTOCOL); 1 for
    # plugins installed before it was declared.
    channel_protocol: int = 1
    # The email providers it offers (core/integrations/email/providers.py), as written in its
    # server.yaml's `email:` section. Only plugins installed from a repository have them.
    email_providers: list[dict[str, Any]] = field(default_factory=list)
    # A login of lo9i's its MCP server gets instead of one of its own (core/mcp/logins.py); "" for none.
    model_login: str = ""
    # Its processes get the user's ssh agent (core/mcp/ssh_agent.py).
    ssh_agent: bool = False
    # Its processes open apps on the user's screen, through the login session (core/login_session.py).
    login_session: bool = False
    # Its processes can tell the user something themselves, on the channels they name (core/mcp/notices.py).
    notify: bool = False
    # Other plugins' read-only tools its processes may call through lo9i (core/mcp/calls.py): tool names by plugin.
    calls: dict[str, list[str]] = field(default_factory=dict)
    # Other plugins' tools that change things its processes may call the same way, as `calls`.
    changes: dict[str, list[str]] = field(default_factory=dict)
    # Its processes get a key of its own for encrypting its data (core/mcp/data_key.py).
    data_key: bool = False
    # A named subagent it brings (core/mcp/subagents.py): its name ("" for none), what it's for, its prompt file in
    # the plugin's folder, the model it runs on, and the tools and plugins it gets.
    subagent_name: str = ""
    subagent_description: str = ""
    subagent_prompt: str = ""
    subagent_model: str = ""
    subagent_tools: list[str] = field(default_factory=list)
    subagent_plugins: list[str] = field(default_factory=list)
    # Its MCP server, a local one, keeps running instead of stopping while idle (core/mcp/on_demand.py).
    keep_alive: bool = False
    # The provider it signs in to and the scopes it asks for (core/mcp/plugin_oauth.py); "" when it doesn't.
    oauth_provider: str = ""
    oauth_scopes: list[str] = field(default_factory=list)
    # A coding agent it brings (docs/agent-plugins.md): the apps' command that hands a conversation to it
    # (/claude), its name, and the worker the daemon runs for each of its tasks (core/agent_tasks/).
    agent_command: str = ""
    agent_name: str = ""
    agent_worker: str = ""
    agent_args: list[str] = field(default_factory=list)
    # Its plugin's check of the values it was given, run before they're saved (core/mcp/checks.py): a command and
    # its arguments, or a tool of its MCP server, which the agent never gets; "" for none.
    check_command: str = ""
    check_args: list[str] = field(default_factory=list)
    check_tool: str = ""
    # Its list for the day, a tool of its MCP server lo9i calls itself (core/mcp/today.py), which the agent never gets;
    # "" for none.
    today_tool: str = ""
    # Its count beside its page in the web app's sidebar, a tool of its MCP server lo9i calls itself
    # (core/mcp/badges.py), which the agent never gets; "" for none.
    badge_tool: str = ""
    # What its page holds, listed under it in the web app's sidebar: a tool of its MCP server lo9i calls itself
    # (core/mcp/page_items.py), which the agent never gets; "" for none.
    page_items_tool: str = ""
    # The SSH hosts it keeps, a tool of its MCP server lo9i calls itself to move to one (core/mcp/ssh_hosts.py), which
    # the agent never gets: it gives their passwords. "" for none.
    ssh_hosts_tool: str = ""
    # The variables coding tasks in a folder run with, a tool of its MCP server lo9i calls itself as each starts
    # (core/mcp/task_environment.py), which the agent never gets; "" for none.
    task_environment_tool: str = ""
    # Which env or header values are the user's keys (keys.py): its fields, for a plugin installed
    # from a repository. One added by hand has all of them as keys.
    keys: list[str] = field(default_factory=list)
    # What the apps show beside it, as its plugin declared it (core/repositories/icons.py's PluginIcon);
    # empty for one added by hand or installed before icons.
    icon: dict[str, Any] = field(default_factory=dict)

    @property
    def transport(self) -> str:
        """stdio or http for an MCP server; none for a plugin without MCP tools (a chat channel, an
        email provider)."""
        if self.command:
            return "stdio"
        return "http" if self.url else "none"

    @property
    def is_mcp(self) -> bool:
        """It has MCP tools to connect to."""
        return bool(self.command or self.url)

    def selects(self, tool: str) -> bool:
        """Whether the agent gets this tool of the server. Never its check, its list for the day, its badge or its
        page's items, which only lo9i calls."""
        if self.only_lo9i_calls(tool):
            return False
        if self.include:
            return _matches(tool, self.include)
        return not _matches(tool, self.exclude)

    def only_lo9i_calls(self, tool: str) -> bool:
        """Its check, its list for the day (core/mcp/today.py), its badge (core/mcp/badges.py), its page's items
        (core/mcp/page_items.py), its SSH hosts (core/mcp/ssh_hosts.py) and its tasks' variables
        (core/mcp/task_environment.py): lo9i calls them itself; the apps don't list them."""
        only_lo9i = (
            self.today_tool,
            self.badge_tool,
            self.page_items_tool,
            self.ssh_hosts_tool,
            self.task_environment_tool,
        )
        return self.checks_with(tool) or (bool(tool) and tool in only_lo9i)

    def checks_with(self, tool: str) -> bool:
        """Whether this tool is the check of the values its plugin was given (core/mcp/checks.py)."""
        return bool(self.check_tool) and tool == self.check_tool

    def returns_outside(self, tool: str) -> bool:
        """Whether this tool's results are data from outside: every tool's on an untrusted server, the tools its
        plugin names on a trusted one."""
        return not self.trusted or _matches(tool, self.outside)

    def asks_first(self, tool: str) -> bool:
        """Whether this tool of the server asks the user before each call, however the server is trusted."""
        return _matches(tool, self.approve)


def validate(server: McpServer) -> None:
    """Raises McpServerError for settings that can't work."""
    if not _NAME.match(server.name):
        raise McpServerError(
            said("The name must be 1-24 lowercase letters, digits, - or _, starting with a letter or digit.")
        )
    if server.command.strip() and server.url.strip():
        raise McpServerError(said("Give either a command (local server) or a URL (remote server), not both."))
    if not (server.command.strip() or server.url.strip() or server.channel_command.strip() or _runs_nothing(server)):
        raise McpServerError(said("Give either a command (local server) or a URL (remote server)."))
    if server.url and not server.url.startswith(("https://", "http://")):
        raise McpServerError(said("The URL must start with https:// or http://."))


def _runs_nothing(server: McpServer) -> bool:
    """A plugin with no process of its own: email presets, an agent whose worker runs per task, or a named
    subagent."""
    return bool(server.email_providers or server.agent_worker.strip() or server.subagent_name)


async def load_all(store: BaseStore) -> list[McpServer]:
    items = await store.asearch(_NAMESPACE, limit=1000)
    return sorted((_from_record(item.value) for item in items), key=lambda s: s.name)


async def load(store: BaseStore, name: str) -> McpServer:
    """Raises McpServerError for an unknown server."""
    item = await store.aget(_NAMESPACE, name)
    if item is None:
        raise McpServerError(said("No MCP server named {name}.", name=name))
    return _from_record(item.value)


def _from_record(value: dict[str, Any]) -> McpServer:
    """Settings a record kept from an older version (an agent's `agent_tool`) are left out: the plugin
    is updated to the current format to use them."""
    known = McpServer.__dataclass_fields__
    return McpServer(**{k: v for k, v in value.items() if k in known})


async def save(store: BaseStore, server: McpServer) -> None:
    validate(server)
    await store.aput(_NAMESPACE, server.name, asdict(server))


async def set_icon(store: BaseStore, name: str, icon: dict[str, Any]) -> None:
    """Raises McpServerError for an unknown server."""
    await _set(store, name, "icon", icon)


async def set_task_environment_tool(store: BaseStore, name: str, tool: str) -> None:
    """Raises McpServerError for an unknown server."""
    await _set(store, name, "task_environment_tool", tool)


async def _set(store: BaseStore, name: str, field: str, value: object) -> None:
    """The record's `field` alone: its keys, kept apart (keys.py), and every other setting stay as saved."""
    item = await store.aget(_NAMESPACE, name)
    if item is None:
        raise McpServerError(said("No MCP server named {name}.", name=name))
    await store.aput(_NAMESPACE, name, {**item.value, field: value})


async def remove(store: BaseStore, name: str) -> None:
    await load(store, name)
    await store.adelete(_NAMESPACE, name)


def _matches(tool: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(tool, pattern) for pattern in patterns)
