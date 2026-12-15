"""A plugin calling another plugin's read-only tool through lo9i (core/mcp/calls.py, docs/plugin-calls.md): its
processes send the token the daemon gave them, which reaches only this route and the notices', and only for their own
plugin (daemon/auth.py). A trusted client (the Unix socket) may call for any plugin, held to what that plugin
declares all the same."""

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from lo9i.core.agent import AssistantService
from lo9i.core.i18n import message, said
from lo9i.core.mcp.calls import CallRefusedError, CallUnavailableError
from lo9i.daemon.auth import is_trusted, plugin_of


class PluginCall(BaseModel):
    plugin: str = Field(min_length=1, max_length=24)
    tool: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class PluginCallResult(BaseModel):
    # The tool answered with an error; `text` says what.
    is_error: bool
    # Its text, and its structured result when it gives one: data from outside, for the plugin to show as such.
    text: str
    structured: dict[str, Any] | None = None


def add_plugin_call_routes(app: FastAPI, service: AssistantService) -> None:
    @app.post("/plugins/{name}/calls")
    async def call_plugin_tool(name: str, body: PluginCall, request: Request) -> PluginCallResult:
        """403: another plugin's token, or a call it doesn't declare or that doesn't only read; 503: the other plugin
        is off, missing or not running; 504: it didn't answer in time."""
        if not is_trusted(request) and plugin_of(request) != name:
            raise HTTPException(403, said("A plugin's token calls only as its own plugin."))
        try:
            done = await service.plugin_calls.call(name, body.plugin, body.tool, body.arguments)
        except CallRefusedError as e:
            raise HTTPException(403, message(e)) from e
        except CallUnavailableError as e:
            raise HTTPException(503, message(e)) from e
        except TimeoutError as e:
            raise HTTPException(504, said("{plugin} didn't answer in time.", plugin=body.plugin)) from e
        return PluginCallResult(is_error=done.is_error, text=done.text, structured=done.structured)
