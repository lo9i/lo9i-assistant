"""This computer's own browser: a device the owner marks from the Unix socket counts as the owner on the localhost
port from a loopback address, so running code here doesn't ask on a chat channel; nowhere else, and no device can
mark itself."""

import httpx
import pytest

from lo9i.core.config import settings
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER


@pytest.fixture
def app(service):
    return create_app(service, RunHub())


@pytest.fixture
def asked_by(service, monkeypatch) -> list[str | None]:
    """Who each repository added was asked by, as the route passes it to the service."""
    seen: list[str | None] = []

    async def add_repository(url: str, token: str, asked: str | None):
        seen.append(asked)
        raise RuntimeError("stop here")

    monkeypatch.setattr(service, "add_repository", add_repository)
    return seen


def _socket(app) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=trusted(app))
    return httpx.AsyncClient(transport=transport, base_url="http://lo9i", headers={CLIENT_HEADER: "cli"})


def _browser(app, token: str, base_url: str, ip: str) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(ip, 51000))
    headers = {CLIENT_HEADER: "web", "Authorization": f"Bearer {token}"}
    return httpx.AsyncClient(transport=transport, base_url=base_url, headers=headers)


_LOCAL = f"http://localhost:{settings.daemon_port}"


async def _paired(app) -> tuple[str, str]:
    """A device's id and token."""
    async with _socket(app) as cli:
        code = (await cli.post("/devices/pairing")).json()["code"]
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 51000))
    async with httpx.AsyncClient(transport=transport, base_url=_LOCAL, headers={CLIENT_HEADER: "web"}) as browser:
        paired = (await browser.post("/auth/pair/token", json={"code": code, "name": "local-web"})).json()
    return paired["device"]["id"], paired["token"]


async def _add_repository(app, token: str, base_url: str = _LOCAL, ip: str = "127.0.0.1") -> None:
    async with _browser(app, token, base_url, ip) as browser:
        with pytest.raises(RuntimeError):
            await browser.post("/repositories", json={"url": "https://example.com/plugins"})


async def _mark(app, device_id: str, on: bool = True) -> None:
    async with _socket(app) as cli:
        assert (await cli.put(f"/devices/{device_id}/this-computer", json={"on": on})).status_code == 200


async def test_a_device_marked_as_this_computers_is_the_owner_on_the_localhost_port(app, asked_by):
    device_id, token = await _paired(app)
    await _add_repository(app, token)
    await _mark(app, device_id)
    await _add_repository(app, token)
    await _mark(app, device_id, on=False)
    await _add_repository(app, token)
    assert asked_by == ["local-web", None, "local-web"]


async def test_the_mark_counts_only_from_loopback_on_the_localhost_port(app, asked_by):
    device_id, token = await _paired(app)
    await _mark(app, device_id)
    await _add_repository(app, token, base_url="https://localhost")
    await _add_repository(app, token, base_url=f"http://localhost:{settings.daemon_port + 1}")
    await _add_repository(app, token, ip="203.0.113.7")
    assert asked_by == ["local-web", "local-web", "local-web"]


async def test_a_device_cant_mark_itself(app, asked_by):
    device_id, token = await _paired(app)
    async with _browser(app, token, _LOCAL, "127.0.0.1") as browser:
        response = await browser.put(f"/devices/{device_id}/this-computer", json={"on": True})
        assert response.status_code == 403
        assert (await browser.get("/auth/me")).json()["device"]["this_computer"] is False
    await _add_repository(app, token)
    assert asked_by == ["local-web"]


async def test_marking_an_unknown_device_is_a_404(app):
    async with _socket(app) as cli:
        assert (await cli.put("/devices/nope/this-computer", json={"on": True})).status_code == 404
