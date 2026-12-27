"""The token a plugin's processes call lo9i with, for what a plugin may ask of lo9i itself: telling the user something
(notices.py, `notify: true`) and calling another plugin's read-only tools (calls.py, `calls:`). A plugin that declares
either gets the daemon's address and its token in its processes' env (`with_token`); the token reaches only its own
`POST /plugins/<name>/notices` and `POST /plugins/<name>/calls` (daemon/auth.py), each of which checks the plugin
declares what it asks for.

The token is an HMAC of the plugin's name with a key made when the daemon starts, so the processes the daemon starts get
a working one, and every earlier one stops working with a restart."""

import hashlib
import hmac
import secrets
from dataclasses import replace

from lo9i.core.config import settings
from lo9i.core.mcp.servers import McpServer

URL_ENV = "LO9I_URL"
PLUGIN_ENV = "LO9I_PLUGIN"
TOKEN_ENV = "LO9I_PLUGIN_TOKEN"

_KEY = secrets.token_bytes(32)


def token(plugin: str) -> str:
    return f"{plugin}.{_mac(plugin)}"


def plugin_for(given: str) -> str | None:
    """The plugin a token was made for; None for anything else."""
    plugin, dot, mac = given.rpartition(".")
    if not dot or not plugin or not hmac.compare_digest(mac, _mac(plugin)):
        return None
    return plugin


def _mac(plugin: str) -> str:
    return hmac.new(_KEY, plugin.encode(), hashlib.sha256).hexdigest()


def with_token(server: McpServer) -> McpServer:
    """The server with the daemon's address and its token in its env, when it sends notices or calls other plugins."""
    if not (server.notify or server.calls or server.changes):
        return server
    env = {URL_ENV: f"http://127.0.0.1:{settings.daemon_port}", PLUGIN_ENV: server.name, TOKEN_ENV: token(server.name)}
    return replace(server, env={**server.env, **env})
