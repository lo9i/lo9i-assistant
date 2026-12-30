"""How Settings' cards are laid out (daemon/settings_cards.py)."""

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


MODEL = {"id": "model", "columns": 2, "collapsed": True, "column": 1, "of_columns": 2}
SPENDING = {"id": "spending", "columns": 0, "collapsed": False, "column": 0, "of_columns": 0}


async def test_each_tab_keeps_its_layout_until_it_goes_back_to_its_own(http):
    assert (await http.get("/settings/cards")).json() == {"tabs": {}}
    await http.put("/settings/cards/model", json={"cards": [SPENDING, MODEL]})
    answer = await http.put("/settings/cards/usage", json={"cards": [{"id": "tokens"}]})
    usage = [{"id": "tokens", "columns": 0, "collapsed": False, "column": 0, "of_columns": 0}]
    assert answer.json() == {"tabs": {"model": [SPENDING, MODEL], "usage": usage}}
    assert (await http.delete("/settings/cards/model")).json() == {"tabs": {"usage": usage}}
    assert (await http.delete("/settings/cards/never")).json() == {"tabs": {"usage": usage}}


async def test_a_change_is_announced_to_the_other_apps(http, service):
    await http.put("/settings/cards/model", json={"cards": [MODEL]})
    async with asyncio.timeout(2):
        async for event in service.bus.subscribe():
            if event.kind == "settings_cards":
                return


async def test_what_isnt_a_layout_is_refused(http):
    assert (await http.put("/settings/cards/a b", json={"cards": []})).status_code == 422
    assert (await http.put("/settings/cards/model", json={"cards": [{**MODEL, "columns": 9}]})).status_code == 422
