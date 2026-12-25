"""Why a model stopped writing, read from a reply's `response_metadata`, where each provider's LangChain package keeps
the reason under its API's own name and with its own words."""

from enum import Enum, auto
from typing import Any

from langchain_core.messages import AIMessage


class Stop(Enum):
    """The ways a reply isn't whole."""

    FILTERED = auto()
    LENGTH = auto()
    DROPPED = auto()
    REFUSED = auto()
    # Nothing in it, though the provider says it ended well.
    EMPTY = auto()
    # It has something, and ended with a reason not known here: it may be whole.
    UNKNOWN = auto()


# OpenAI's chat API and those like it (Copilot, OpenRouter, Mistral, Gemini), Anthropic, Bedrock, Ollama.
_KEYS = ("finish_reason", "stop_reason", "stopReason", "done_reason")
_FINISHED = frozenset(
    {
        *("stop", "end_turn", "stop_sequence", "eos", "eos_token", "complete", "completed"),
        *("tool_calls", "tool_call", "tool_use", "function_call"),
    }
)
_STOPS = {
    Stop.FILTERED: (
        *("content_filter", "content_filtered", "guardrail_intervened"),
        *("safety", "recitation", "blocklist", "prohibited_content", "spii", "image_safety"),
    ),
    Stop.LENGTH: ("length", "max_tokens", "max_output_tokens", "model_length", "model_context_window_exceeded"),
    Stop.DROPPED: ("error", "failed", "incomplete"),
    Stop.REFUSED: ("refusal",),
}
_BY_REASON = {reason: stop for stop, reasons in _STOPS.items() for reason in reasons}
# Their APIs always give a reason: a stream of theirs that ended without one was cut.
_ALWAYS_SAY = frozenset({"openai", "anthropic", "openrouter"})


def reason_of(reply: AIMessage) -> str:
    """The provider's own word for why the reply ended, "" when it gave none."""
    metadata: dict[str, Any] = reply.response_metadata
    # OpenAI's Responses API: a status, and why when it's incomplete.
    details = metadata.get("incomplete_details")
    found = [details.get("reason") if isinstance(details, dict) else None]
    found += [metadata.get(key) for key in (*_KEYS, "status")]
    return next((str(reason) for reason in found if reason), "")


def stop_of(reply: AIMessage) -> Stop | None:
    """Why the reply isn't whole; None when it is."""
    reason = reason_of(reply).lower()
    if stop := _BY_REASON.get(reason):
        return stop
    if not reason and reply.response_metadata.get("model_provider") in _ALWAYS_SAY:
        return Stop.DROPPED
    if not reply.text.strip() and not reply.tool_calls:
        return Stop.EMPTY
    return None if not reason or reason in _FINISHED else Stop.UNKNOWN
