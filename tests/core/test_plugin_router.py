"""The plugin router (core/plugin_router/), with Ollama's answers faked: no test reaches the network."""

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.store.memory import InMemoryStore

import lo9i.core.agent.service as service_module
from lo9i.core.agent import AssistantService, Session
from lo9i.core.config import settings
from lo9i.core.conversation import turn_header
from lo9i.core.plugin_router import setting
from lo9i.core.plugin_router.descriptions import describe
from lo9i.core.plugin_router.router import PluginRouter
from lo9i.core.plugin_router.setting import PluginRouterSetting, PluginRouterSettingError
from lo9i.core.repositories import source
from lo9i.core.skills import store as skills
from lo9i.core.tools.registry import tool_groups
from tests.conftest import collect

ON = PluginRouterSetting(enabled=True)
DEFERRED = {"billing": ["create_invoice"], "email": ["send_email"], "trips": ["add_trip"]}


class Ollama(httpx.AsyncBaseTransport):
    """Answers each question with its score, 0.05 when it has none, or does what `answer` says instead."""

    def __init__(self, **scores: float) -> None:
        self.scores = scores
        self.asked: list[dict[str, Any]] = []
        self.answer: Callable[[], httpx.Response] | None = None
        self.held: asyncio.Event | None = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://localhost:11434/v1/systemone"
        body = json.loads(await request.aread())
        self.asked.append(body)
        if self.held is not None:
            await self.held.wait()
        if self.answer is not None:
            return self.answer()
        answers = {k: {"type": "noul", "noul": self.scores.get(k, 0.05)} for k in body["questions"]}
        return httpx.Response(200, json={"model": body["model"], "answers": answers, "usage": {}})


async def _router(ollama: Ollama, saved: PluginRouterSetting = ON, wait_seconds: float = 5) -> PluginRouter:
    store = InMemoryStore()
    await setting.save(store, saved)
    return PluginRouter(store, ollama, wait_seconds)


async def test_it_picks_every_plugin_from_the_threshold_on():
    ollama = Ollama(billing=0.91, email=0.3, trips=0.29)
    router = await _router(ollama)
    assert await router.pick([HumanMessage("email the ERICNET invoices")], DEFERRED) == {"billing", "email"}
    [body] = ollama.asked
    assert body["model"] == "d1" and body["state"] == "email the ERICNET invoices"
    question = {"type": "noul", "instructions": "Does answering this need tools for: trips (add_trip)?"}
    assert body["questions"]["trips"] == question


async def test_it_is_off_until_turned_on_and_then_asks_nothing_when_theres_nothing_to_ask():
    ollama = Ollama(billing=0.9)
    assert await PluginRouter(InMemoryStore(), ollama).pick([HumanMessage("hi")], DEFERRED) == set()
    router = await _router(ollama)
    assert await router.pick([HumanMessage("hi")], {}) == set()
    noted = HumanMessage([turn_header.note_block("A task ended.")])  # a turn with no words of the user's
    assert await router.pick([HumanMessage("invoice it"), noted], DEFERRED) == set()
    assert ollama.asked == []


async def test_the_message_is_asked_about_without_its_header_after_the_start_of_the_one_before():
    ollama = Ollama()
    before = HumanMessage("is the pi up? " + "x" * 5000)
    last = HumanMessage([turn_header.note_block("a note"), {"type": "text", "text": "restart it"}])
    await (await _router(ollama)).pick([before, AIMessage("Yes."), last], DEFERRED)
    state = ollama.asked[0]["state"]
    assert state.startswith("is the pi up?") and state.endswith("\nrestart it")
    assert len(state) < 400 and "a note" not in state and "Yes." not in state


def _refused() -> httpx.Response:
    raise httpx.ConnectError("connection refused")


@pytest.mark.parametrize(
    "answer",
    [
        _refused,
        lambda: httpx.Response(404, json={"error": "model 'd1' not found"}),
        lambda: httpx.Response(200, text="<html>"),
        lambda: httpx.Response(200, json={"answers": {"billing": {}}}),
    ],
    ids=["down", "no model", "not json", "no score"],
)
async def test_a_model_that_cant_answer_picks_nothing_and_is_logged_once(answer, caplog):
    ollama = Ollama(billing=0.9)
    ollama.answer = answer
    router = await _router(ollama)
    with caplog.at_level(logging.INFO, "lo9i.core.plugin_router"):
        for _ in range(3):
            assert await router.pick([HumanMessage("invoice it")], DEFERRED) == set()
        assert len(caplog.records) == 1 and caplog.records[0].levelno == logging.INFO
        ollama.answer = None
        assert await router.pick([HumanMessage("invoice it")], DEFERRED) == {"billing"}
        ollama.answer = answer
        await router.pick([HumanMessage("invoice it")], DEFERRED)
    assert len(caplog.records) == 2  # it had answered in between


async def test_a_slow_model_isnt_waited_for_nor_cancelled_so_it_gets_to_load():
    ollama = Ollama(billing=0.9)
    ollama.held = asyncio.Event()
    router = await _router(ollama, wait_seconds=0.01)
    assert await router.pick([HumanMessage("invoice it")], DEFERRED) == set()
    assert await router.pick([HumanMessage("and this one")], DEFERRED) == set()
    assert len(ollama.asked) == 1  # nothing else is asked while the first goes on
    ollama.held.set()
    async with asyncio.timeout(5):
        while router._busy():
            await asyncio.sleep(0)
    router._wait_seconds = 5
    assert await router.pick([HumanMessage("now")], DEFERRED) == {"billing"}


def test_a_plugin_is_described_by_its_skill_else_its_server_yaml_else_its_tools(tmp_path):
    skills.save("invoices", "Making invoices.", "Make them.")
    source.write(skills.folder("invoices"), source.Source("https://example.com/extras", ".", "c1", server="billing"))
    for name, text in {"billing": "Argentine invoices", "maps": "Places and routes", "broken": "a: [b"}.items():
        folder = tmp_path / "mcp" / name
        folder.mkdir(parents=True)
        (folder / "server.yaml").write_text(text if name == "broken" else f"description: {text}\n")
    described = describe({"billing": ["a"], "maps": ["b"], "broken": ["c"], "mine": ["d", "e"], "email": ["f"]})
    assert described == {
        "billing": "Making invoices.",
        "maps": "Places and routes",
        "broken": "broken (c)",
        "mine": "mine (d, e)",
        "email": "Send and read the user's email",
    }


def test_each_of_the_assistants_groups_has_a_description():
    groups = {name: [tool.name for tool in tools] for name, tools in tool_groups(settings.toolsets).items()}
    assert [name for name, text in describe(groups).items() if text.startswith(f"{name} (")] == []


@pytest.mark.parametrize(
    "wrong",
    [PluginRouterSetting(url="localhost"), PluginRouterSetting(model=" "), PluginRouterSetting(threshold=1.1)],
)
async def test_settings_that_cant_work_arent_saved(wrong):
    store = InMemoryStore()
    with pytest.raises(PluginRouterSettingError):
        await setting.save(store, wrong)
    assert await setting.load(store) == setting.DEFAULT


@pytest.fixture
def ollama(monkeypatch: pytest.MonkeyPatch) -> Ollama:
    """What the service's router reaches; named before `service` in a test, so it's there when that one opens."""
    fake = Ollama()
    monkeypatch.setattr(service_module, "PluginRouter", lambda store: PluginRouter(store, fake))
    return fake


def _names(tools: list[Any]) -> set[str]:
    return {t["function"]["name"] for t in tools if isinstance(t, dict)}


async def _say(service: AssistantService, session: Session, text: str) -> None:
    await collect(service.send(session, text))


async def test_picked_plugins_are_loaded_for_the_reply_stay_loaded_and_arent_asked_about_again(ollama, service, script):
    await service.set_plugin_router_setting(ON)
    session = Session("owner", "cli", await service.new_thread("owner"))
    ollama.scores = {"email": 0.92}
    await _say(service, session, "email the ERICNET invoices")
    assert {"load_tools", "send_email"} <= _names(script.bound[0]) and "schedule_job" not in _names(script.bound[0])
    ollama.scores = {"jobs": 0.9}
    await _say(service, session, "do it every Monday")
    assert {"load_tools", "send_email", "schedule_job"} <= _names(script.bound[1])
    assert "email" in ollama.asked[0]["questions"] and "email" not in ollama.asked[1]["questions"]
    ollama.scores = {}
    await _say(service, session, "tell me a joke")
    assert script.bound[2] == script.bound[1]  # nothing new: the same tools, and the prompt cache keeps hitting
    assert script.requests[0][0].text == script.requests[2][0].text


async def test_the_reply_goes_on_without_ollama_and_load_tools_still_works(ollama, service, script):
    await service.set_plugin_router_setting(ON)
    ollama.answer = _refused
    session = Session("owner", "cli", await service.new_thread("owner"))
    script.call("load_tools", plugin="email").reply("done")
    await _say(service, session, "email it")
    assert _names(script.bound[0]) == {"load_tools"} and "send_email" in _names(script.bound[1])


async def test_nothing_is_asked_while_its_off_or_in_a_scheduled_run(ollama, service):
    session = Session("owner", "cli", await service.new_thread("owner"))
    await _say(service, session, "email it")
    await service.set_plugin_router_setting(ON)
    await _say(service, Session("owner", "worker", "job:a:1"), "Task: email it")
    assert ollama.asked == []
