"""Ollama's own API: where it is, by the Ollama provider's fields, and the models pulled there with what each can do
(core/llm/listing.py). The chat model itself is LangChain's."""

from collections.abc import Mapping
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ValidationError

from lo9i.core.i18n import said

LOCAL = "http://localhost:11434"
# What a model that writes replies can do, and one that only answers questions with how likely each yes is.
CHAT, DECISION = "completion", "decision"
_TIMEOUT = 5


class OllamaError(Exception):
    """Ollama couldn't be reached or didn't list its models. The text says why."""


@dataclass(frozen=True)
class OllamaModel:
    id: str
    capabilities: frozenset[str]


class _Tag(BaseModel):
    name: str
    capabilities: list[str] = []


class _Tags(BaseModel):
    models: list[_Tag]


def address(values: Mapping[str, str]) -> str:
    """Where the provider's fields say it is; on this computer when they don't."""
    return (values.get("base_url") or LOCAL).strip().rstrip("/")


async def list_models(url: str, transport: httpx.AsyncBaseTransport | None = None) -> list[OllamaModel]:
    """The models pulled there. Raises OllamaError. `transport` replaces the network in tests."""
    try:
        async with httpx.AsyncClient(transport=transport, timeout=_TIMEOUT) as http:
            response = await http.get(f"{url}/api/tags")
        response.raise_for_status()
        tags = _Tags.model_validate_json(response.content).models
    except (httpx.HTTPStatusError, ValidationError) as e:
        raise OllamaError(said("{url} answered, but not as Ollama does.", url=url)) from e
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise OllamaError(said("Couldn't reach Ollama at {url}.", url=url)) from e
    # Named as Ollama takes them, without the tag it assumes.
    return [OllamaModel(tag.name.removesuffix(":latest"), frozenset(tag.capabilities)) for tag in tags]
