"""Asking the decision model: Ollama's /v1/systemone answers yes-or-no questions about a text with how likely each yes
is, without writing any text."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ValidationError

from lo9i.core.i18n import said

_PATH = "/v1/systemone"
# The most questions a request takes.
_MAX_QUESTIONS = 64
# An answer can wait for Ollama to load the model first; reaching Ollama can't take long.
_MAX_ERROR = 200
_TIMEOUT = httpx.Timeout(60, connect=3)


class DecisionError(Exception):
    """The model didn't answer: no Ollama there, no such model, or an answer that isn't one. The text says which."""


@dataclass(frozen=True)
class DecisionModel:
    # Ollama's address, without a slash at its end.
    url: str
    model: str


class _Answer(BaseModel):
    noul: float


class _Answers(BaseModel):
    answers: dict[str, _Answer]


async def ask(
    model: DecisionModel,
    state: str,
    questions: Mapping[str, str],
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, float]:
    """How likely each question's yes is, from 0 to 1, by its key. Raises DecisionError. `transport` replaces the
    network in tests."""
    keys = list(questions)
    parts = [keys[i : i + _MAX_QUESTIONS] for i in range(0, len(keys), _MAX_QUESTIONS)]
    async with httpx.AsyncClient(transport=transport, timeout=_TIMEOUT) as http:
        answered = await asyncio.gather(*(_ask(http, model, state, {k: questions[k] for k in p}) for p in parts))
    return {key: likely for part in answered for key, likely in part.items()}


async def check(model: DecisionModel) -> None:
    """Asks it one question. Raises DecisionError when it doesn't answer."""
    await ask(model, "hello", {"greeting": "Is this a greeting?"})


async def _ask(
    http: httpx.AsyncClient, model: DecisionModel, state: str, questions: Mapping[str, str]
) -> dict[str, float]:
    asked = {key: {"type": "noul", "instructions": question} for key, question in questions.items()}
    body = {"model": model.model, "state": state, "questions": asked}
    try:
        response = await http.post(f"{model.url}{_PATH}", json=body)
        response.raise_for_status()
        answers = _Answers.model_validate_json(response.content).answers
    except httpx.HTTPStatusError as e:
        why = e.response.text[:_MAX_ERROR]
        raise DecisionError(said("Ollama can't decide with {model}: {error}", model=model.model, error=why)) from e
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise DecisionError(said("Couldn't reach Ollama at {url}.", url=model.url)) from e
    except ValidationError as e:
        raise DecisionError(said("{url} answered, but not as Ollama does.", url=model.url)) from e
    return {key: answer.noul for key, answer in answers.items()}
