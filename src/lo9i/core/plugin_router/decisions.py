"""Asking the decision model: Ollama's /v1/systemone answers yes-or-no questions about a text with how likely each yes
is, without writing any text."""

import asyncio
from collections.abc import Mapping

import httpx
from pydantic import BaseModel, ValidationError

from lo9i.core.plugin_router.setting import PluginRouterSetting

_PATH = "/v1/systemone"
# The most questions a request takes.
_MAX_QUESTIONS = 64
# An answer can wait for Ollama to load the model first; reaching Ollama can't take long.
_TIMEOUT = httpx.Timeout(60, connect=3)


class DecisionError(Exception):
    """The model didn't answer: no Ollama there, no such model, or an answer that isn't one."""


class _Answer(BaseModel):
    noul: float


class _Answers(BaseModel):
    answers: dict[str, _Answer]


async def ask(
    setting: PluginRouterSetting,
    state: str,
    questions: Mapping[str, str],
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, float]:
    """How likely each question's yes is, from 0 to 1, by its key. Raises DecisionError. `transport` replaces the
    network in tests."""
    keys = list(questions)
    parts = [keys[i : i + _MAX_QUESTIONS] for i in range(0, len(keys), _MAX_QUESTIONS)]
    async with httpx.AsyncClient(transport=transport, timeout=_TIMEOUT) as http:
        answered = await asyncio.gather(*(_ask(http, setting, state, {k: questions[k] for k in p}) for p in parts))
    return {key: likely for part in answered for key, likely in part.items()}


async def _ask(
    http: httpx.AsyncClient, setting: PluginRouterSetting, state: str, questions: Mapping[str, str]
) -> dict[str, float]:
    asked = {key: {"type": "noul", "instructions": question} for key, question in questions.items()}
    body = {"model": setting.model, "state": state, "questions": asked}
    try:
        response = await http.post(f"{setting.url}{_PATH}", json=body)
        response.raise_for_status()
        answers = _Answers.model_validate_json(response.content).answers
    except (httpx.HTTPError, httpx.InvalidURL, ValidationError) as e:
        raise DecisionError(f"{type(e).__name__}: {e}") from e
    return {key: answer.noul for key, answer in answers.items()}
