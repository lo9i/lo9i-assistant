"""A reply the model didn't finish: stopped by its content filter or the length limit, cut by a dropped connection, or
empty. Each is logged with its conversation and the reason the provider gave (core/llm/stops.py). An empty reply and
a dropped one are asked for once more. What still isn't whole keeps the text that came, followed by a short note saying
why it stops there, so nothing is saved blank or looks finished when it isn't.

As a backup's note (backup_replies.py), these stream after the reply's own words and stay in its text, so history
shows the reply as it showed live. Only the text of a cut reply is kept: a tool call or a thought in it may be cut
too, and one cut short must neither run nor go back to the provider."""

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGenerationChunk
from langgraph.config import get_stream_writer
from langgraph.store.base import BaseStore

from lo9i.core.events import TextDelta
from lo9i.core.i18n import chosen, translatable
from lo9i.core.llm.errors import StreamBrokenError, connection_dropped, provider_failed, too_large
from lo9i.core.llm.stops import Stop, reason_of, stop_of

logger = logging.getLogger(__name__)

# Asks this model for the reply.
Ask = Callable[[BaseChatModel], Awaitable[BaseMessage]]

_NOTES = {
    Stop.FILTERED: translatable("(The model's content filter stopped this reply.)"),
    Stop.LENGTH: translatable("(The reply hit the length limit.)"),
    Stop.DROPPED: translatable("(The model's connection dropped.)"),
    Stop.REFUSED: translatable("(The model declined this request.)"),
    Stop.EMPTY: translatable("(The model sent an empty reply.)"),
}
_AGAIN = translatable("(The model's connection dropped, so it's answering again.)")
_OPEN_COMMENT = re.compile(r"<!--(?:(?!-->).)*\Z", re.DOTALL)
_FENCE = re.compile(r"^\s*```", re.MULTILINE)


@dataclass(frozen=True)
class _Attempt:
    message: AIMessage
    # None for a whole reply.
    stop: Stop | None
    error: Exception | None = None

    @property
    def worth_repeating(self) -> bool:
        return self.stop is Stop.DROPPED or (self.stop is not None and not self.message.text.strip())


class _Written(AsyncCallbackHandler):
    """What a model call has written so far, which is lost with the call when its stream breaks."""

    def __init__(self) -> None:
        self.started = False
        self.text = ""

    async def on_llm_new_token(
        self, token: str | list[str | dict[str, Any]], *, chunk: Any = None, **kwargs: Any
    ) -> None:
        self.started = True
        if isinstance(chunk, ChatGenerationChunk):
            self.text += chunk.message.text
        elif isinstance(token, str):
            self.text += token


async def whole_reply(ask: Ask, llm: BaseChatModel, store: BaseStore, thread_id: str) -> BaseMessage:
    """The model's reply, asked for once more when it came empty or its connection dropped; one that stopped early
    ends with a note. Raises StreamBrokenError when the connection dropped again, and any other error of the call as
    it is."""
    first = await _attempt(ask, llm, thread_id)
    if not first.worth_repeating:
        return await _noted(first, store)
    shown = await _add(store, first.message.text, _AGAIN) if first.message.text else ""
    try:
        second = await _attempt(ask, llm, thread_id)
    except Exception as e:
        if shown and provider_failed(e):
            raise StreamBrokenError(shown) from e
        raise
    if second.stop is Stop.DROPPED:
        shown = _closed(shown + second.message.text)
        if not shown and second.error is not None:
            raise second.error
        raise StreamBrokenError(shown) from second.error
    return led_by(shown, await _noted(second, store))


async def dropped_reply(shown: str, store: BaseStore) -> AIMessage:
    """What a reply had `shown` when its connection dropped for good, saying so."""
    return AIMessage(await _add(store, shown, _NOTES[Stop.DROPPED], ending=""))


def led_by(before: str, reply: BaseMessage) -> BaseMessage:
    """`reply` with the text that showed before it."""
    if not before or not isinstance(reply, AIMessage):
        return reply
    content = reply.content
    if isinstance(content, str):
        return reply.model_copy(update={"content": before + content})
    first = content[0] if content else None
    if isinstance(first, dict) and first.get("type") == "text":
        # In the same block: history shows each block on a line of its own.
        led = [{**first, "text": before + str(first.get("text", ""))}, *content[1:]]
    else:
        led = [{"type": "text", "text": before}, *content]
    return reply.model_copy(update={"content": led})


async def _attempt(ask: Ask, llm: BaseChatModel, thread_id: str) -> _Attempt:
    written = _Written()
    # On the model, beside its meter: in the call's config it would replace the run's callbacks (llm.metered).
    callbacks = llm.callbacks if isinstance(llm.callbacks, list) else []
    try:
        reply = await ask(llm.model_copy(update={"callbacks": [*callbacks, written]}))
    except Exception as e:
        if too_large(e) or not (written.started or connection_dropped(e)):
            raise
        _log(thread_id, f"a broken stream ({type(e).__name__}: {e})", written.text)
        return _Attempt(AIMessage(written.text), Stop.DROPPED, e)
    if not isinstance(reply, AIMessage):
        raise TypeError(f"The model answered with a {type(reply).__name__}.")
    stop, reason = stop_of(reply), reason_of(reply)
    if stop is not None:
        _log(thread_id, reason or "no reason", reply.text)
    return _Attempt(reply, None if stop is Stop.UNKNOWN else stop)


def _log(thread_id: str, reason: str, text: str) -> None:
    logger.warning("A reply in %s ended with %s, %s.", thread_id, reason, "cut short" if text.strip() else "empty")


async def _noted(attempt: _Attempt, store: BaseStore) -> AIMessage:
    message, stop = attempt.message, attempt.stop
    if stop is None:
        return message
    # A refusal shows live as the run's error (core/stream_events.py).
    text = await _add(store, message.text, _NOTES[stop], ending="", live=stop is not Stop.REFUSED)
    return AIMessage(
        [{"type": "text", "text": text}],
        id=message.id,
        response_metadata=message.response_metadata,
        usage_metadata=message.usage_metadata,
    )


async def _add(store: BaseStore, text: str, note: str, ending: str = "\n\n", live: bool = True) -> str:
    """`text` with the note after it, in the user's language, streamed too when `live`."""
    added = _closing(text) + (await chosen(store))(note) + ending
    if live:
        get_stream_writer()(TextDelta(added))
    return text + added


def _closed(text: str) -> str:
    """`text` with what a note or another model's reply after it needs, streamed too."""
    if added := _closing(text):
        get_stream_writer()(TextDelta(added))
    return text + added


def _closing(text: str) -> str:
    """What ends a text cut anywhere, so a note after it shows: a comment or a code block left open would take it."""
    if not text.strip():
        return ""
    comment = " -->" if _OPEN_COMMENT.search(text) else ""
    fence = "\n```" if len(_FENCE.findall(text)) % 2 else ""
    ended = text.endswith("\n\n") and not comment and not fence
    return "" if ended else f"{comment}{fence}\n\n"
