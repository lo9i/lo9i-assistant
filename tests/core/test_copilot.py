"""The Copilot provider: GitHub token exchanged for a Copilot token, requests signed and sent to the
account's host, who started each request, a retry on a rejected token, and structured answers."""

import json

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from openai import PermissionDeniedError
from pydantic import BaseModel

from lo9i.core.attachments import Attachment, hydrate, reference
from lo9i.core.llm import build_structured, copilot
from lo9i.core.llm.choice import ModelChoice
from lo9i.core.llm.copilot import CopilotAuthError, CopilotTokens

_EXCHANGE = "https://api.github.com/copilot_internal/v2/token"
_HOST = "api.business.githubcopilot.com"


class _Copilot:
    """Fake GitHub and Copilot APIs. The next chat requests are refused with the statuses in `rejections`."""

    def __init__(self, answer: dict | None = None) -> None:
        self.exchanges = 0
        self.requests: list[httpx.Request] = []
        self.rejections: list[int] = []
        self.answer = answer or {"role": "assistant", "content": "Hi!"}

    def handler(self, request: httpx.Request) -> httpx.Response:
        if str(request.url) == _EXCHANGE:
            return self._exchange(request)
        # A copy: a retry sends the same request object again with new headers.
        self.requests.append(
            httpx.Request(request.method, request.url, headers=request.headers, content=request.content)
        )
        if self.rejections:
            return httpx.Response(self.rejections.pop(0), json={"error": {"message": "refused"}})
        return httpx.Response(200, json=_completion(self.answer))

    def _exchange(self, request: httpx.Request) -> httpx.Response:
        if request.headers["Authorization"] != "token gh-right":
            return httpx.Response(401, json={"message": "Bad credentials"})
        self.exchanges += 1
        token = f"copilot-{self.exchanges}"
        return httpx.Response(
            200, json={"token": token, "expires_at": 4102444800, "endpoints": {"api": f"https://{_HOST}"}}
        )


def _completion(message: dict) -> dict:
    finish = "tool_calls" if message.get("tool_calls") else "stop"
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 0,
        "model": "claude-opus-5.5",
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
    }


def _model(fake: _Copilot, token: str = "gh-right"):
    return copilot.chat_model("claude-opus-5.5", token, 1000, transport=httpx.MockTransport(fake.handler))


async def test_requests_go_signed_to_the_accounts_host():
    fake = _Copilot()
    reply = await _model(fake).ainvoke([HumanMessage("hi")])
    assert reply.text == "Hi!"
    request = fake.requests[0]
    assert request.url.host == _HOST and request.url.path == "/chat/completions"
    assert request.headers["Authorization"] == "Bearer copilot-1"
    assert request.headers["Copilot-Integration-Id"] == "vscode-chat" and request.headers["X-Initiator"] == "user"
    assert json.loads(request.content)["max_completion_tokens"] == 1000


async def test_a_request_after_tool_results_is_the_agents_and_reuses_the_token():
    fake = _Copilot()
    model = _model(fake)
    call = AIMessage("", tool_calls=[{"id": "t1", "name": "bash", "args": {"command": "ls"}}])
    await model.ainvoke([HumanMessage("list"), call, ToolMessage("f.txt", tool_call_id="t1")])
    await model.ainvoke([HumanMessage("again")])
    assert [r.headers["X-Initiator"] for r in fake.requests] == ["agent", "user"]
    assert fake.exchanges == 1


async def test_images_from_tools_go_after_the_results_and_dont_count_as_the_user():
    fake = _Copilot()
    call = AIMessage("", tool_calls=[{"id": "t1", "name": "chart", "args": {}}])
    image = reference(Attachment("chart.png", "image/png", b"\x89PNG fake"))
    result = ToolMessage("sales", tool_call_id="t1", artifact=[image])
    await _model(fake).ainvoke(hydrate([HumanMessage("chart it"), call, result], images_in_tool_results=False))
    messages = json.loads(fake.requests[0].content)["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "tool", "user"]
    assert "image_url" not in json.dumps(messages[2]) and "image_url" in json.dumps(messages[3])
    assert fake.requests[0].headers["X-Initiator"] == "agent"


async def test_pdfs_go_as_where_theyre_saved_since_copilot_takes_only_text_and_images():
    """A PDF, the user's or an email's, made Copilot refuse the request, and every later one of its conversation."""
    fake = _Copilot()
    pdf = reference(Attachment("trip.pdf", "application/pdf", b"%PDF-1.7"))
    call = AIMessage("", tool_calls=[{"id": "t1", "name": "read_email", "args": {}}])
    result = ToolMessage("Mail text", tool_call_id="t1", artifact=[pdf])
    messages = hydrate([HumanMessage([pdf]), call, result], images_in_tool_results=False, pdfs=False)
    await _model(fake).ainvoke(messages)
    sent = json.loads(fake.requests[0].content)["messages"]
    parts = [part for m in sent if isinstance(m["content"], list) for part in m["content"]]
    assert {part["type"] for part in parts} == {"text"}
    assert sum("trip.pdf (application/pdf) saved at" in part["text"] for part in parts) == 2


async def test_the_assistants_earlier_replies_go_as_text_which_copilot_reads():
    fake = _Copilot()
    earlier = AIMessage([{"type": "text", "text": "Pick ", "index": 0}, {"type": "text", "text": "(a) or (b)."}])
    call = AIMessage([], tool_calls=[{"id": "t1", "name": "bash", "args": {}}])
    history = [HumanMessage("options?"), earlier, HumanMessage("a"), call, ToolMessage("ok", tool_call_id="t1")]
    await _model(fake).ainvoke(history)
    sent = [m for m in json.loads(fake.requests[0].content)["messages"] if m["role"] == "assistant"]
    assert [m["content"] for m in sent] == ["Pick (a) or (b).", None]
    assert sent[1]["tool_calls"][0]["id"] == "t1"


@pytest.mark.parametrize("status", [401, 403])
async def test_a_rejected_token_is_exchanged_again_and_the_request_retried(status: int):
    fake = _Copilot()
    fake.rejections = [status]
    reply = await _model(fake).ainvoke([HumanMessage("hi")])
    assert reply.text == "Hi!" and fake.exchanges == 2
    assert [r.headers["Authorization"] for r in fake.requests] == ["Bearer copilot-1", "Bearer copilot-2"]


async def test_a_request_refused_with_a_new_token_too_fails_after_one_retry():
    fake = _Copilot()
    fake.rejections = [403, 403]
    with pytest.raises(PermissionDeniedError):
        await _model(fake).ainvoke([HumanMessage("hi")])
    assert fake.exchanges == 2 and len(fake.requests) == 2


async def test_a_wrong_github_token_says_so():
    fake = _Copilot()
    tokens = CopilotTokens("gh-wrong", httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)))
    with pytest.raises(CopilotAuthError, match="rejected COPILOT_GITHUB_TOKEN"):
        await tokens.current()
    with pytest.raises(CopilotAuthError, match="isn't set"):
        await CopilotTokens("", httpx.AsyncClient()).current()


class Title(BaseModel):
    title: str


async def test_structured_answers_come_through_a_tool_call_on_copilot(monkeypatch):
    fake = _Copilot(
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "t1", "type": "function", "function": {"name": "Title", "arguments": '{"title": "Rome"}'}}
            ],
        }
    )
    real = copilot.chat_model
    transport = httpx.MockTransport(fake.handler)
    monkeypatch.setattr(
        copilot, "chat_model", lambda model, token, max_tokens: real(model, "gh-right", 1000, transport)
    )
    model = ModelChoice("copilot", "claude-opus-5.5", "claude-sonnet-5.5", {"api_key": "gh-right"})
    answer = await build_structured(model, "claude-opus-5.5", Title).ainvoke([HumanMessage("Title this")])
    assert answer == Title(title="Rome")
    body = json.loads(fake.requests[0].content)
    assert body["tool_choice"] == "auto" and "response_format" not in body
    assert body["messages"][-1]["content"] == "Answer only by calling the Title tool."


async def test_the_accounts_chat_models_are_listed_from_its_host():
    fake = _Copilot()
    models = {
        "data": [
            {"id": "claude-opus-5.5", "name": "Claude Opus 5.5", "capabilities": {"type": "chat"}},
            {"id": "gpt-5", "name": "GPT-5", "capabilities": {"type": "chat"}, "model_picker_enabled": True},
            {"id": "text-embedding-3", "capabilities": {"type": "embeddings"}},
            {"id": "hidden", "capabilities": {"type": "chat"}, "model_picker_enabled": False},
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == _EXCHANGE:
            return fake.handler(request)
        assert (request.url.host, request.url.path) == (_HOST, "/models")
        return httpx.Response(200, json=models)

    listed = await copilot.list_models("gh-right", transport=httpx.MockTransport(handler))
    assert listed == [("claude-opus-5.5", "Claude Opus 5.5"), ("gpt-5", "GPT-5")]
    with pytest.raises(CopilotAuthError, match="rejected"):
        await copilot.list_models("gh-wrong", transport=httpx.MockTransport(handler))


async def test_a_models_context_window_comes_from_copilots_model_list():
    fake = _Copilot()
    limits = {"max_context_window_tokens": 200_000, "max_prompt_tokens": 168_000}
    models = {
        "data": [
            {"id": "claude-opus-5.5", "capabilities": {"type": "chat", "limits": limits}},
            {"id": "gpt-5", "capabilities": {"type": "chat", "limits": {"max_prompt_tokens": 128_000}}},
            {"id": "old", "capabilities": {"type": "chat"}},
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return fake.handler(request) if str(request.url) == _EXCHANGE else httpx.Response(200, json=models)

    transport = httpx.MockTransport(handler)
    assert await copilot.context_window("gh-right", "claude-opus-5.5", transport) == 200_000
    assert await copilot.context_window("gh-right", "gpt-5", transport) == 128_000
    assert await copilot.context_window("gh-right", "old", transport) is None
    assert await copilot.context_window("gh-right", "missing", transport) is None
