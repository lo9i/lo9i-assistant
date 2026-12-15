"""What a plugin's processes get of the user's when they ask for it: their ssh agent (ssh_agent.py), their login
session (core/login_session.py), and a token of the plugin's own (plugin_token.py) to tell them something (notices.py)
or call other plugins' read-only tools (calls.py). Added when a process starts, never saved with the plugin."""

from lo9i.core import login_session
from lo9i.core.mcp import plugin_token, ssh_agent
from lo9i.core.mcp.servers import McpServer


def with_user(server: McpServer) -> McpServer:
    return plugin_token.with_token(ssh_agent.with_agent(login_session.with_session(server)))
