"""The conversation that works on a pull request, by its link (daemon/work_conversations.py)."""

import httpx
import pytest

from lo9i.core.agent import Session
from lo9i.core.conversation import work_conversations
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER
from tests.conftest import collect

PR = "https://github.com/me/app/pull/31"
NONE = {"thread_id": None, "title": ""}


@pytest.fixture
async def http(service):
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub(service.bus))))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "web"}
    ) as client:
        yield client


async def _asked(http: httpx.AsyncClient) -> dict:
    return (await http.get("/work-conversations", params={"link": PR})).json()


async def test_the_conversation_kept_for_a_link_until_its_deleted(http, service, script):
    assert await _asked(http) == NONE
    session = Session("owner", "web", "owner:abc")
    kept = await http.put("/work-conversations", json={"link": PR, "thread_id": session.thread_id})
    # Nothing was written there yet, so there's nothing to go on in.
    assert kept.json() == await _asked(http) == NONE
    script.reply("On it.")
    await collect(service.send(session, "Address #31"))
    assert (await _asked(http))["thread_id"] == session.thread_id
    assert (await http.get("/work-conversations", params={"link": PR + "2"})).json() == NONE
    await service.delete_conversation("owner", session.thread_id)
    assert await _asked(http) == NONE
    assert await work_conversations.current(service.store, "owner", PR) is None


async def test_only_https_links_and_the_health_checks_causes(http):
    for link in ("javascript:x", "lo9i:other/ab12", "lo9i:cause/"):
        answer = await http.put("/work-conversations", json={"link": link, "thread_id": "owner:abc"})
        assert answer.status_code == 422
    answer = await http.put("/work-conversations", json={"link": "lo9i:cause/ab12", "thread_id": "owner:abc"})
    assert answer.status_code == 200
