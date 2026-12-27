"""The conversation that works on a pull request, by its link (daemon/work_conversations.py)."""

import asyncio
from pathlib import Path

import httpx
import pytest

from lo9i.core.agent import Session
from lo9i.core.agent_tasks.service import AgentTaskError
from lo9i.core.conversation import work_conversations
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER
from tests.conftest import collect
from tests.core.test_handoffs import agent_plugin, asked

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


def _ask(text: str, folder: Path, **more: object) -> dict:
    return {"link": PR, "command": "claude", "folder": str(folder), "text": text, **more}


async def _state(http: httpx.AsyncClient) -> dict | None:
    found = (await http.post("/work-conversations/states", json={"links": [PR, PR + "2"]})).json()
    return found[0] if found else None


async def _ends(http: httpx.AsyncClient) -> dict:
    async with asyncio.timeout(20):
        while (state := await _state(http)) is None or state["status"] == "running":
            await asyncio.sleep(0.05)
    return state


async def test_one_task_at_a_time_works_on_a_pull_request_then_goes_on_in_its_conversation(http, service, tmp_path):
    await service.add_mcp_server(agent_plugin())
    assert await _state(http) is None
    both = [http.post("/work-conversations/work", json=_ask("work a while", tmp_path)) for _ in range(2)]
    first, second = [answer.json() for answer in await asyncio.gather(*both)]
    assert sorted([first["started"], second["started"]]) == [False, True]
    assert first["thread_id"] == second["thread_id"] == (await _asked(http))["thread_id"]
    running = await _state(http)
    assert running is not None and running["status"] == "running"
    # Nor in a new conversation while it runs.
    again = await http.post("/work-conversations/work", json=_ask("again", tmp_path, new=True))
    assert again.json() == {"thread_id": first["thread_id"], "started": False}
    (tmp_path / "release").touch()
    ended = await _ends(http)
    assert (ended["link"], ended["status"], bool(ended["at"])) == (PR, "done", True)
    assert [task["prompt"] for task in asked()] == ["work a while"]
    # Ended, it's asked again in the same conversation.
    after = await http.post("/work-conversations/work", json=_ask("break", tmp_path))
    assert after.json() == {"thread_id": first["thread_id"], "started": True}
    assert (await _ends(http))["status"] == "failed"


async def test_a_task_running_from_before_a_restart_still_counts(http, service, tmp_path):
    await service.add_mcp_server(agent_plugin())
    await http.post("/work-conversations/work", json=_ask("work a while", tmp_path))
    async with asyncio.timeout(20):
        while not asked():
            await asyncio.sleep(0.02)
    # Another hub: the one of a daemon started again, which knows of no run.
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub(service.bus))))
    headers = {CLIENT_HEADER: "web"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as restarted:
        async with asyncio.timeout(20):
            while (state := await _state(restarted)) is None or state["status"] != "running":
                await asyncio.sleep(0.02)
        answer = await restarted.post("/work-conversations/work", json=_ask("again", tmp_path))
        assert answer.json()["started"] is False
    (tmp_path / "release").touch()
    await _ends(http)
    assert len(asked()) == 1


async def test_work_that_couldnt_start_says_why_or_reads_as_failed(http, service, tmp_path, monkeypatch):
    await service.add_mcp_server(agent_plugin())
    missing = await http.post("/work-conversations/work", json=_ask("go", tmp_path / "none"))
    assert missing.status_code == 400 and await _state(http) is None

    async def cant(*_: object) -> str:
        raise AgentTaskError("no variables")

    monkeypatch.setattr(service.agent_tasks, "converse", cant)
    await http.post("/work-conversations/work", json=_ask("go", tmp_path))
    assert (await _ends(http))["status"] == "failed"
