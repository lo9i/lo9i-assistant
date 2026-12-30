"""Settings' collapsed cards (daemon/settings_cards.py)."""

import asyncio

import httpx
import pytest

from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER


@pytest.fixture
async def http(service):
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub(service.bus))))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "web"}
    ) as client:
        yield client


async def test_each_card_stays_collapsed_until_its_expanded(http):
    assert (await http.get("/settings/cards")).json() == {"collapsed": []}
    await http.put("/settings/cards/model", json={"collapsed": True})
    answer = await http.put("/settings/cards/web-search", json={"collapsed": True})
    assert answer.json() == {"collapsed": ["model", "web-search"]}
    await http.put("/settings/cards/model", json={"collapsed": False})
    await http.put("/settings/cards/never-collapsed", json={"collapsed": False})
    assert (await http.get("/settings/cards")).json() == {"collapsed": ["web-search"]}


async def test_every_collapsed_card_is_listed(http):
    cards = [f"card-{n:02}" for n in range(30)]
    for card in cards:
        await http.put(f"/settings/cards/{card}", json={"collapsed": True})
    assert (await http.get("/settings/cards")).json() == {"collapsed": cards}


async def test_a_change_is_announced_to_the_other_apps(http, service):
    await http.put("/settings/cards/model", json={"collapsed": True})
    async with asyncio.timeout(2):
        async for event in service.bus.subscribe():
            if event.kind == "settings_cards":
                return


async def test_a_name_that_isnt_one_is_refused(http):
    assert (await http.put("/settings/cards/a b", json={"collapsed": True})).status_code == 422
