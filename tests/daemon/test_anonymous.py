"""Anonymous conversations over the API: started with POST /threads, deleted once the last app on one closes it."""

import httpx
import pytest

from lo9i.core import conversations
from lo9i.core.agent import Session
from lo9i.core.anonymous import is_anonymous
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER, CLIENT_ID_HEADER
from tests.conftest import collect


@pytest.fixture
async def http(service):
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub())))
    headers = {CLIENT_HEADER: "test", CLIENT_ID_HEADER: "me"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as http:
        yield http


@pytest.fixture
async def started(http, service) -> str:
    """An anonymous conversation with a message, which this client is on."""
    thread_id = (await http.post("/threads", json={"anonymous": True})).json()["thread_id"]
    await collect(service.send(Session("owner", "web", thread_id), "hello"))
    return thread_id


async def _listed(service) -> list[str]:
    return [c.thread_id for c in await conversations.anonymous(service.store, "owner")]


async def test_a_new_conversation_is_ordinary_unless_asked(http, started):
    assert is_anonymous(started)
    for asked in ({}, {"json": {"anonymous": False}}):
        assert not is_anonymous((await http.post("/threads", **asked)).json()["thread_id"])


async def test_the_list_marks_it(http, started):
    listed = (await http.get("/conversations")).json()
    assert [(c["thread_id"], c["anonymous"]) for c in listed] == [(started, True)]


async def test_the_list_comes_a_page_at_a_time(http, service, started):
    other = await service.new_thread("owner")
    await collect(service.send(Session("owner", "web", other), "plan a trip"))

    async def listed(query: str) -> list[str]:
        return [c["thread_id"] for c in (await http.get(f"/conversations?{query}")).json()]

    assert await listed("limit=1") == [other]
    assert await listed("limit=1&offset=1&chats=true") == [started]
    assert await listed("q=trip&limit=20") == [other]
    assert (await http.get("/conversations?limit=0")).status_code == 422


async def test_leaving_it_deletes_it_once_no_other_client_is_on_it(http, service, started):
    other = {CLIENT_ID_HEADER: "other"}
    assert (await http.post(f"/conversations/{started}/resume", headers=other)).status_code == 200
    await http.post("/threads/leave")
    assert await _listed(service) == [started]
    await http.post("/threads/leave", headers=other)
    assert await _listed(service) == []
    assert (await http.post(f"/conversations/{started}/resume")).status_code == 404


async def test_closing_it_waits_for_the_client_on_it_and_deleting_doesnt(http, service, started):
    await http.post(f"/conversations/{started}/close")
    assert await _listed(service) == [started]
    assert (await http.delete(f"/conversations/{started}")).status_code == 200
    assert await _listed(service) == []
