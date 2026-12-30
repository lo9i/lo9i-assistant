"""The layout the user gave a plugin page's cards (daemon/page_cards.py), kept per plugin and key."""

import httpx
import pytest

from lo9i.core.agent import McpServer
from lo9i.core.mcp import servers
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER

LAID = [
    {"id": "map", "columns": 4, "collapsed": False, "column": 0, "of_columns": 0},
    {"id": "budget", "columns": 0, "collapsed": True, "column": 2, "of_columns": 3},
]


@pytest.fixture
async def http(service):
    for name in ("trips", "hosts"):
        await servers.save(service.store, McpServer(name, command=f"{name}-mcp", page_command=f"{name}-web"))
    await servers.save(service.store, McpServer("maps", command="maps-mcp"))
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub(service.bus))))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "web"}
    ) as client:
        yield client


async def test_a_layout_is_kept_per_plugin_and_key_until_its_reset(http):
    assert (await http.get("/pages/trips/cards/trip")).json() == {"cards": None}
    assert (await http.put("/pages/trips/cards/trip", json={"cards": LAID})).json() == {"cards": LAID}
    assert (await http.get("/pages/trips/cards/trip")).json() == {"cards": LAID}
    assert (await http.get("/pages/trips/cards/list")).json() == {"cards": None}
    assert (await http.get("/pages/hosts/cards/trip")).json() == {"cards": None}
    assert (await http.delete("/pages/trips/cards/trip")).json() == {"cards": None}
    assert (await http.get("/pages/trips/cards/trip")).json() == {"cards": None}


@pytest.mark.parametrize(
    "cards",
    [
        [{"id": "map", "columns": 5}],
        [{"id": "map", "column": 25}],
        [{"id": "a b", "columns": 1}],
        [{"id": f"c{n}"} for n in range(101)],
    ],
)
async def test_a_layout_that_isnt_one_is_refused(http, cards):
    assert (await http.put("/pages/trips/cards/trip", json={"cards": cards})).status_code == 422
    assert (await http.get("/pages/trips/cards/trip")).json() == {"cards": None}


async def test_a_card_saved_without_saying_so_is_whole(http):
    answer = await http.put("/pages/trips/cards/trip", json={"cards": [{"id": "map", "columns": 2}]})
    assert answer.json() == {"cards": [{"id": "map", "columns": 2, "collapsed": False, "column": 0, "of_columns": 0}]}


async def test_a_plugin_without_a_page_has_no_layout(http):
    for name in ("maps", "nothing"):
        answer = await http.put(f"/pages/{name}/cards/trip", json={"cards": LAID})
        assert answer.status_code == 404 and name in answer.json()["detail"]
