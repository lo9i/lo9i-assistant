"""A plugin telling the user something itself (core/mcp/notices.py, daemon/plugin_notices.py): its token reaches only
its own notices; each channel goes on its own and says how it went."""

import httpx
import pytest

from lo9i.core.config import settings
from lo9i.core.conversation import sent
from lo9i.core.integrations.email import smtp
from lo9i.core.integrations.email.errors import EmailError
from lo9i.core.mcp import notices, plugin_token, servers, user
from lo9i.core.mcp.servers import McpServer
from lo9i.core.outbox import DeliveryError
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER


class _Chat:
    def __init__(self, error: str = "") -> None:
        self.sent: list[str] = []
        self.error = error

    async def send(self, text: str) -> list[str]:
        if self.error:
            raise DeliveryError(self.error)
        self.sent.append(text)
        return ["1"]


@pytest.fixture
async def mail(service, monkeypatch):
    mails: list[tuple[list[str], str, str]] = []

    async def verify(config):
        pass

    async def send(config, to, subject, body, attachments=()):
        mails.append((to, subject, body))

    monkeypatch.setattr(smtp, "verify", verify)
    monkeypatch.setattr(smtp, "send", send)
    await service.add_email_account("", "smtp.test", 587, "me", "pw", "me@test.com", "")
    return mails


@pytest.fixture
async def app(service):
    await servers.save(service.store, McpServer("hosts", command="uv", notify=True))
    await servers.save(service.store, McpServer("quiet", command="uv"))
    return create_app(service, RunHub(service.bus))


def _client(app, token: str = "") -> httpx.AsyncClient:
    headers = {CLIENT_HEADER: "plugin"} | ({"Authorization": f"Bearer {token}"} if token else {})
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1", headers=headers)


async def test_each_channel_goes_on_its_own_and_says_how_it_went(app, service, mail):
    telegram = _Chat()
    service.outbox.register("telegram", telegram)
    service.outbox.register("slack", _Chat("Slack is offline."))
    notice = {"text": "web is down\nHTTP 500", "channels": ["telegram", "slack", "email", "whatsapp"]}
    async with _client(app, plugin_token.token("hosts")) as http:
        answer = await http.post("/plugins/hosts/notices", json=notice)
    assert answer.status_code == 200
    got = {d["channel"]: d["ok"] for d in answer.json()["deliveries"]}
    assert got == {"telegram": True, "slack": False, "email": True, "whatsapp": False}
    assert telegram.sent == ["web is down\nHTTP 500"]
    assert mail == [(["me@test.com"], "web is down", "web is down\nHTTP 500\n\n— hosts")]
    recorded = await sent.take(service.store, settings.owner_id, "telegram")
    assert len(recorded) == 1 and "HTTP 500" in str(recorded[0])


async def test_email_goes_only_to_the_users_own_addresses(app, mail):
    notice = {"text": "Hi", "channels": ["email"], "email_to": "someone@else.com"}
    async with _client(app, plugin_token.token("hosts")) as http:
        answer = (await http.post("/plugins/hosts/notices", json=notice)).json()
    assert answer["deliveries"][0]["ok"] is False and "someone@else.com" in answer["deliveries"][0]["detail"]
    assert mail == []


async def test_an_email_that_fails_says_why(app, mail, monkeypatch):
    async def fails(config, to, subject, body, attachments=()):
        raise EmailError("The server said no.")

    monkeypatch.setattr(smtp, "send", fails)
    async with _client(app, plugin_token.token("hosts")) as http:
        answer = (await http.post("/plugins/hosts/notices", json={"text": "Hi", "channels": ["email"]})).json()
    assert answer["deliveries"] == [{"channel": "email", "ok": False, "detail": "The server said no."}]


async def test_a_plugins_token_reaches_only_its_own_notices(app):
    async with _client(app, plugin_token.token("hosts")) as http:
        assert (await http.post("/plugins/quiet/notices", json={"text": "x", "channels": ["email"]})).status_code == 403
        assert (await http.get("/memory")).status_code == 403
        assert (await http.get("/plugins/hosts/notices")).status_code == 403
    async with _client(app, "hosts.forged") as http:
        assert (await http.post("/plugins/hosts/notices", json={"text": "x", "channels": ["x"]})).status_code == 401


async def test_only_a_plugin_that_declares_it_sends_notices(service, app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=trusted(app)), base_url="http://127.0.0.1", headers={CLIENT_HEADER: "test"}
    ) as http:
        assert (await http.post("/plugins/quiet/notices", json={"text": "x", "channels": ["x"]})).status_code == 404
        assert (await http.post("/plugins/gone/notices", json={"text": "x", "channels": ["x"]})).status_code == 404
        sent_here = await http.post("/plugins/hosts/notices", json={"text": "x", "channels": ["nowhere"]})
        assert sent_here.json()["deliveries"][0]["ok"] is False


def test_its_processes_get_the_address_and_their_token():
    env = user.with_user(McpServer("hosts", command="uv", notify=True)).env
    assert plugin_token.plugin_for(env[plugin_token.TOKEN_ENV]) == "hosts" and env[plugin_token.PLUGIN_ENV] == "hosts"
    assert env[plugin_token.URL_ENV] == f"http://127.0.0.1:{settings.daemon_port}"
    assert plugin_token.TOKEN_ENV not in user.with_user(McpServer("quiet", command="uv")).env


def test_notify_must_be_true_or_false():
    assert notices.parse(None) is False and notices.parse(True) is True
    with pytest.raises(ValueError):
        notices.parse("yes")
