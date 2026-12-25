"""Replies the model didn't finish: a content filter, the length limit, a dropped connection, an empty reply. Each is
logged with its reason, an empty or dropped one is asked for once more, and none is saved blank or silently cut. The
model is Copilot's own client on a fake network, so the reasons come through as they do from the provider."""

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from langchain_core.messages import AIMessage

import lo9i.core.graph as graph_module
from lo9i.core import language
from lo9i.core.events import Error, TextDelta, ToolStarted
from lo9i.core.llm import backups, copilot
from lo9i.core.llm.backups import Backup
from lo9i.core.llm.stops import Stop, stop_of
from tests.conftest import collect

_FILTERED = "(The model's content filter stopped this reply.)"
_LENGTH = "(The reply hit the length limit.)"
_DROPPED = "(The model's connection dropped.)"
_AGAIN = "(The model's connection dropped, so it's answering again.)"
_EMPTY = "(The model sent an empty reply.)"


class _Stream(httpx.AsyncByteStream):
    """A streamed answer: its words, then `finish`, the end with no reason (""), or a broken connection (None)."""

    def __init__(self, words: list[str], finish: str | None, call: dict | None) -> None:
        self._deltas: list[dict[str, Any]] = [{"role": "assistant", "content": ""}, *({"content": w} for w in words)]
        if call:
            self._deltas.append({"tool_calls": [call]})
        self._finish = finish

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for delta in self._deltas:
            yield _event(delta, None)
        if self._finish is None:
            raise httpx.ReadError("connection reset")
        if self._finish:
            yield _event({}, self._finish)
        yield b"data: [DONE]\n\n"


def _event(delta: dict, finish: str | None) -> bytes:
    choice = {"index": 0, "delta": delta, "finish_reason": finish}
    chunk = {"id": "c1", "object": "chat.completion.chunk", "created": 0, "model": "m", "choices": [choice]}
    return f"data: {json.dumps(chunk)}\n\n".encode()


class _Provider:
    def __init__(self) -> None:
        self.answers: list[_Stream] = []
        self.requests: list[dict] = []

    def answer(self, *words: str, finish: str | None = "stop", call: dict | None = None) -> "_Provider":
        self.answers.append(_Stream(list(words), finish, call))
        return self

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            return httpx.Response(200, json={"token": "t", "expires_at": 4102444800})
        self.requests.append(json.loads(request.content))
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=self.answers.pop(0))


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch, script: Any) -> _Provider:
    fake = _Provider()
    transport = httpx.MockTransport(fake.handler)
    monkeypatch.setattr(
        graph_module, "build_llm", lambda choice, model: copilot.chat_model(model, "gh", 1000, transport)
    )
    return fake


async def _ask(service: Any) -> tuple[str, str, list[Any]]:
    """The reply as it showed live, as history shows it, and the run's events."""
    session = await service.session("owner", "web")
    events = await collect(service.send(session, "hi"))
    live = "".join(e.text for e in events if isinstance(e, TextDelta))
    shown = (await service.conversation_messages(session.thread_id))[-1]
    return live, shown.text, events


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name.endswith("cut_replies") and r.levelno == logging.WARNING]


async def test_a_whole_reply_is_left_as_it_is(provider, service, caplog):
    provider.answer("Hel", "lo.")
    live, saved, _ = await _ask(service)
    assert live == saved == "Hello."
    assert _warnings(caplog) == []


@pytest.mark.parametrize(("finish", "note"), [("content_filter", _FILTERED), ("length", _LENGTH)])
async def test_a_reply_stopped_early_keeps_its_text_and_says_why(provider, service, caplog, finish, note):
    provider.answer("Cloud models, inclu", "ding your", finish=finish)
    live, saved, events = await _ask(service)
    assert live == saved == f"Cloud models, including your\n\n{note}"
    assert len(provider.requests) == 1 and not any(isinstance(e, Error) for e in events)
    [warning] = _warnings(caplog)
    assert finish in warning and "owner" in warning


async def test_an_empty_reply_is_asked_for_once_more(provider, service, caplog):
    provider.answer(finish="content_filter").answer("Here it is.")
    live, saved, _ = await _ask(service)
    assert live == saved == "Here it is."
    [warning] = _warnings(caplog)
    assert "content_filter" in warning and "empty" in warning


@pytest.mark.parametrize(("finish", "note"), [("content_filter", _FILTERED), ("stop", _EMPTY)])
async def test_a_reply_empty_twice_says_why_instead_of_saving_a_blank(provider, service, caplog, finish, note):
    provider.answer(finish=finish).answer(finish=finish)
    live, saved, _ = await _ask(service)
    assert live == saved == note
    assert len(provider.requests) == 2 and len(_warnings(caplog)) == 2


@pytest.mark.parametrize("ending", [None, ""])
async def test_a_dropped_reply_is_asked_for_once_more(provider, service, caplog, ending):
    provider.answer("Half a rep", finish=ending).answer("The whole reply.")
    live, saved, events = await _ask(service)
    assert live == saved == f"Half a rep\n\n{_AGAIN}\n\nThe whole reply."
    assert not any(isinstance(e, Error) for e in events) and len(_warnings(caplog)) == 1


async def test_a_reply_dropped_twice_keeps_what_came_and_says_so(provider, service):
    provider.answer("Half", finish=None).answer("Half ag", finish=None)
    live, saved, events = await _ask(service)
    assert live == saved == f"Half\n\n{_AGAIN}\n\nHalf ag\n\n{_DROPPED}"
    assert not any(isinstance(e, Error) for e in events)


async def test_dropped_twice_with_nothing_written_the_run_fails(provider, service):
    provider.answer(finish="").answer(finish="")
    session = await service.session("owner", "web")
    events = await collect(service.send(session, "hi"))
    assert [e.message for e in events if isinstance(e, Error)] == ["The model's connection dropped."]
    shown = (await service.conversation_messages(session.thread_id))[-1]
    assert (shown.role, shown.text) == ("error", "The model's connection dropped.")


async def test_a_backup_answers_a_reply_dropped_twice(provider, service, script, monkeypatch):
    monkeypatch.setattr(backups, "build_llm", lambda choice, model: script.model())
    await backups.save(service._storage.store, service.secrets, [Backup("b", "anthropic", "the-backup")])
    provider.answer("Half", finish=None).answer(finish=None)
    script.reply("From the backup.")
    _, saved, _ = await _ask(service)
    assert saved.startswith(f"Half\n\n{_AGAIN}\n\n(") and saved.endswith("the-backup answered.)\n\nFrom the backup.")


async def test_a_tool_call_in_a_cut_reply_doesnt_run(provider, service):
    call = {"index": 0, "id": "t1", "type": "function", "function": {"name": "bash", "arguments": '{"command": "ec'}}
    provider.answer("Running it", finish="length", call=call)
    _, saved, events = await _ask(service)
    assert saved == f"Running it\n\n{_LENGTH}"
    assert not any(isinstance(e, ToolStarted) for e in events)


async def test_the_note_shows_after_a_code_block_cut_open_and_in_the_users_language(provider, service):
    await language.save(service._storage.store, "es")
    provider.answer("```sh\nls", finish="length")
    live, saved, _ = await _ask(service)
    assert live == saved == "```sh\nls\n```\n\n(La respuesta llegó al límite de longitud.)"


@pytest.mark.parametrize(
    ("metadata", "stop"),
    [
        ({"finish_reason": "stop", "model_provider": "openai"}, None),
        ({"stop_reason": "end_turn", "model_provider": "anthropic"}, None),
        ({"stop_reason": "max_tokens"}, Stop.LENGTH),
        ({"stop_reason": "refusal"}, Stop.REFUSED),
        ({"finish_reason": "SAFETY"}, Stop.FILTERED),
        ({"done_reason": "length"}, Stop.LENGTH),
        ({"status": "completed", "model_provider": "openai"}, None),
        ({"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}, Stop.LENGTH),
        ({"finish_reason": "error"}, Stop.DROPPED),
        ({"model_provider": "anthropic"}, Stop.DROPPED),
        ({"finish_reason": "something_new"}, Stop.UNKNOWN),
        ({}, None),
    ],
)
def test_each_providers_reason_is_understood(metadata, stop):
    assert stop_of(AIMessage("some text", response_metadata=metadata)) is stop
