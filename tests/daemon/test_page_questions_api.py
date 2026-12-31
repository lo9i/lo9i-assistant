"""The Ask card's routes (daemon/page_questions.py): a question from a plugin's page runs in the page's conversation,
followed at /runs/<id>/events like any run."""

import httpx
import pytest

from lo9i.core.agent import McpServer
from lo9i.core.mcp import servers
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER, CLIENT_ID_HEADER


@pytest.fixture
async def http(service):
    await servers.save(service.store, McpServer("radar", command="radar-mcp", page_command="radar-web"))
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub(service.bus))))
    headers = {CLIENT_HEADER: "web", CLIENT_ID_HEADER: "card"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as client:
        yield client


async def _ended(http: httpx.AsyncClient, run_id: str) -> str:
    async with http.stream("GET", f"/runs/{run_id}/events") as answer:
        return "".join([line async for line in answer.aiter_lines()])


async def test_a_question_runs_in_the_pages_conversation_until_a_new_one(http, script):
    assert (await http.get("/pages/radar/conversation")).json() == {"thread_id": None}
    script.reply("You're on HomeNet.")
    started = (await http.post("/pages/radar/questions", data={"text": "Which network?", "context": "HomeNet"})).json()
    assert '"Done"' in await _ended(http, started["run_id"])
    shown = (await http.get(f"/conversations/{started['thread_id']}/messages")).json()
    assert [m["text"] for m in shown] == ["Which network?", "You're on HomeNet."]
    assert (await http.get("/pages/radar/conversation")).json() == {"thread_id": started["thread_id"]}
    script.reply("Again.")
    again = (await http.post("/pages/radar/questions", data={"text": "And now?"})).json()
    assert again["thread_id"] == started["thread_id"]
    await _ended(http, again["run_id"])
    assert (await http.delete("/pages/radar/conversation")).json() == {"thread_id": None}
    assert (await http.get("/pages/radar/conversation")).json() == {"thread_id": None}


async def test_a_plugin_without_a_page_isnt_asked(http):
    answer = await http.post("/pages/nothing/questions", data={"text": "Hi"})
    assert answer.status_code == 404 and "nothing" in answer.json()["detail"]


async def test_a_question_carries_its_files_as_a_message_does(http, script):
    script.reply("A cat.")
    files = [("files", ("shot.png", b"png", "image/png"))]
    started = (await http.post("/pages/radar/questions", data={"text": "What's this?"}, files=files)).json()
    await _ended(http, started["run_id"])
    script.reply("Another.")
    alone = (await http.post("/pages/radar/questions", files=files)).json()
    await _ended(http, alone["run_id"])
    shown = (await http.get(f"/conversations/{started['thread_id']}/messages")).json()
    asked = [m["text"] for m in shown if m["role"] == "user"]
    assert "What's this?" in asked[0] and all("[attachment shot.png]" in text for text in asked)
    listed = (await http.get(f"/conversations/{started['thread_id']}/files")).text
    assert "shot.png" in listed


async def test_neither_text_nor_files_isnt_a_question(http):
    assert (await http.post("/pages/radar/questions", data={"text": " "})).status_code == 400


async def test_a_settings_page_is_asked_from_by_its_name(http, script):
    script.reply("Opus.")
    started = (await http.post("/pages/settings%3Amodel/questions", data={"text": "Which model?"})).json()
    await _ended(http, started["run_id"])
    assert (await http.get("/pages/settings%3Amodel/conversation")).json() == {"thread_id": started["thread_id"]}
    assert (await http.post("/pages/settings%3Anothing/questions", data={"text": "Hi"})).status_code == 404
