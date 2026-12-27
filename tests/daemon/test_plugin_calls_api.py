"""A plugin calling another plugin's read-only tool through lo9i (core/mcp/calls.py, daemon/plugin_calls.py): its token
reaches only its own calls, and what lo9i refuses or can't do says so."""

from typing import Any

import httpx
import pytest

from lo9i.core.agent import ServerValues
from lo9i.core.integrations.email.accounts import EmailConfig
from lo9i.core.mcp import calls, own_tools, plugin_token, servers, user
from lo9i.core.mcp.calls import CallRefusedError, CallResult, CallUnavailableError, PluginCalls
from lo9i.core.mcp.servers import McpServer
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER
from tests.core.test_repositories import URL, _problems, _write, repo  # noqa: F401 (a fixture)


class _Calls(PluginCalls):
    def __init__(self) -> None:
        self.made: list[tuple[str, str, str, dict[str, Any]]] = []

    async def call(self, caller: str, plugin: str, tool: str, arguments: dict[str, Any]) -> CallResult:
        if tool == "write":
            raise CallRefusedError("It doesn't only read.")
        if plugin == "off":
            raise CallUnavailableError("off isn't installed, or is off.")
        self.made.append((caller, plugin, tool, arguments))
        return CallResult(False, "[]", {"issues": []})


@pytest.fixture
async def app(service):
    await servers.save(service.store, McpServer("projects", command="uv", calls={"github": ["my_issues"]}))
    service.plugin_calls = _Calls()
    return create_app(service, RunHub(service.bus))


def _client(app, token: str = "") -> httpx.AsyncClient:
    headers = {CLIENT_HEADER: "plugin"} | ({"Authorization": f"Bearer {token}"} if token else {})
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1", headers=headers)


async def test_a_plugin_calls_with_its_token_and_gets_the_result_as_data(app, service):
    call = {"plugin": "github", "tool": "my_issues", "arguments": {"repo": "me/app"}}
    async with _client(app, plugin_token.token("projects")) as http:
        answer = await http.post("/plugins/projects/calls", json=call)
    assert answer.status_code == 200
    assert answer.json() == {"is_error": False, "text": "[]", "structured": {"issues": []}}
    assert service.plugin_calls.made == [("projects", "github", "my_issues", {"repo": "me/app"})]


async def test_what_lo9i_refuses_or_cant_do_says_so(app):
    async with _client(app, plugin_token.token("projects")) as http:
        refused = await http.post("/plugins/projects/calls", json={"plugin": "github", "tool": "write"})
        off = await http.post("/plugins/projects/calls", json={"plugin": "off", "tool": "x"})
    assert (refused.status_code, refused.json()["detail"]) == (403, "It doesn't only read.")
    assert off.status_code == 503


async def test_a_plugins_token_calls_only_as_its_own_plugin(app, service):
    call = {"plugin": "github", "tool": "my_issues"}
    async with _client(app, plugin_token.token("projects")) as http:
        assert (await http.post("/plugins/github/calls", json=call)).status_code == 403
        assert (await http.get("/plugins/projects/calls")).status_code == 403
    async with _client(app, "projects.forged") as http:
        assert (await http.post("/plugins/projects/calls", json=call)).status_code == 401
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=trusted(app)), base_url="http://127.0.0.1", headers={CLIENT_HEADER: "test"}
    ) as http:
        assert (await http.post("/plugins/projects/calls", json=call)).status_code == 200
    assert len(service.plugin_calls.made) == 1


def test_a_plugin_that_calls_others_gets_the_address_and_its_token():
    env = user.with_user(McpServer("projects", command="uv", calls={"github": ["my_issues"]})).env
    assert plugin_token.plugin_for(env[plugin_token.TOKEN_ENV]) == "projects"
    assert calls.declared(McpServer("projects", calls={"github": ["my_issues"]}), "github", "my_issues")
    assert not calls.declared(McpServer("projects", calls={"github": ["my_issues"]}), "github", "close_issue")


_CHANGER = """
description: Trips
format: 11
command: trips-mcp
changes:
  calendar: [create_event]
"""


async def test_a_changes_section_needs_format_11_and_is_kept_on_the_install(service, repo):  # noqa: F811
    _write(repo / "other" / "general" / "old", {"server.yaml": _CHANGER.replace("format: 11", "format: 10")})
    _write(repo / "other" / "general" / "loose", {"server.yaml": _CHANGER.replace("[create_event]", "create_event")})
    _write(repo / "other" / "general" / "trips", {"server.yaml": _CHANGER})
    problems = await _problems(service)
    assert "it changes things with other plugins' tools (changes:), which needs format: 11" in problems
    assert "its changes must map plugin names to lists of tool names" in problems
    await service.install_from_repository(URL, [], [ServerValues("trips")])
    saved = await servers.load(service.store, "trips")
    assert saved.changes == {"calendar": ["create_event"]} and not saved.calls
    assert plugin_token.TOKEN_ENV in user.with_user(saved).env


_CALLER = """
description: Projects
format: 9
command: projects-mcp
calls:
  github: [my_issues, get_issue]
"""


async def test_a_calls_section_needs_format_9_and_is_kept_on_the_install(service, repo):  # noqa: F811
    _write(repo / "other" / "general" / "old", {"server.yaml": _CALLER.replace("format: 9", "format: 8")})
    _write(
        repo / "other" / "general" / "loose", {"server.yaml": _CALLER.replace("[my_issues, get_issue]", "my_issues")}
    )
    _write(repo / "other" / "general" / "projects", {"server.yaml": _CALLER})
    problems = await _problems(service)
    assert "it calls other plugins' tools (calls:), which needs format: 9" in problems
    assert "its calls must map plugin names to lists of tool names" in problems
    await service.install_from_repository(URL, [], [ServerValues("projects")])
    assert (await servers.load(service.store, "projects")).calls == {"github": ["my_issues", "get_issue"]}


async def test_a_plugin_that_declares_it_sends_an_email_with_its_own_files(service, monkeypatch, tmp_path):
    """core/mcp/own_tools.py: never for one that doesn't, nor with a file from outside its data folder."""
    sent = []

    async def send(config, to, subject, body, attachments=()):
        sent.append((to, subject, body, [a.name for a in attachments]))

    async def load(store, box, name=""):
        return EmailConfig(host="smtp.example.com", sender="me@example.com")

    monkeypatch.setattr(own_tools.smtp, "send", send)
    monkeypatch.setattr(own_tools.accounts, "load", load)
    monkeypatch.setattr(own_tools.folders, "data", lambda name: tmp_path / name)
    (tmp_path / "trips").mkdir()
    pdf, outside = tmp_path / "trips" / "chile.pdf", tmp_path / "secret.txt"
    pdf.write_bytes(b"%PDF")
    outside.write_text("secret")
    await servers.save(service.store, McpServer("trips", command="uv", changes={"lo9i": ["send_email"]}))
    await servers.save(service.store, McpServer("projects", command="uv", calls={"lo9i": ["send_email"]}))
    email = {"to": ["ana@example.com"], "subject": "Chile", "body": "Look", "attachments": [str(pdf)]}
    done = await service.plugin_calls.call("trips", "lo9i", "send_email", email)
    assert not done.is_error and sent == [(["ana@example.com"], "Chile", "Look", ["chile.pdf"])]
    for wrong in (
        {"attachments": [str(outside)]},
        {"attachments": [str(tmp_path / "trips" / ".." / "secret.txt")]},
        {"to": ["ana"]},
        {"to": []},
        {"to": [f"a{n}@example.com" for n in range(11)]},
        {"subject": "Chile\nBcc: x@example.com"},
    ):
        assert (await service.plugin_calls.call("trips", "lo9i", "send_email", email | wrong)).is_error, wrong
    for caller, tool in (("projects", "send_email"), ("trips", "bash"), ("gone", "send_email")):
        with pytest.raises(CallRefusedError):
            await service.plugin_calls.call(caller, "lo9i", tool, email)
    assert len(sent) == 1
