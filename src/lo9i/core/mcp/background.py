"""Work an MCP server goes on with after a call returned, and tells lo9i about when it's finished
(docs/background-work.md). lo9i advertises the client extension `lo9i/background`. Each call the assistant
makes carries the conversation it's made in, `_meta["lo9i/origin"]`; the server keeps it with the work and
sends it back in `notifications/lo9i/work_finished`, whose end is then told like a coding agent's task's
(core/background.py). Between `notifications/lo9i/work_started` and the end, a server that runs on demand
(core/mcp/on_demand.py) isn't stopped as idle."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict
from typing import Any

from mcp.client.extension import ClientExtension, NotificationBinding
from mcp.types import RequestParamsMeta
from pydantic import BaseModel, Field

from lo9i.core import untrusted
from lo9i.core.background import Ended, Origin, short
from lo9i.core.hidden_text import strip_hidden

EXTENSION = "lo9i/background"
ORIGIN_META = "lo9i/origin"
STARTED = "notifications/lo9i/work_started"
FINISHED = "notifications/lo9i/work_finished"
# How much of the server's text the user's notification and the assistant's note show.
_NOTICE, _NOTE = 300, 1_000


class WorkStarted(BaseModel):
    # The server's name for the work, unique among its work in progress.
    work: str = Field(min_length=1, max_length=200)
    # The `_meta["lo9i/origin"]` of the call that started it, as it came: the apps list it in that conversation
    # (works.py). Without it, it only holds the server.
    origin: Origin | None = None
    # What it is, for the user (a video's title). Said again with the same `work` once the server knows it.
    title: str = ""


class WorkFinished(BaseModel):
    work: str = Field(min_length=1, max_length=200)
    # The `_meta["lo9i/origin"]` of the call that started the work, as it came.
    origin: Origin
    ok: bool = True
    # What came of it, or what went wrong.
    text: str
    # The assistant tells the user about it at once, unasked, as it does when the work failed.
    follow_up: bool = False


class BackgroundWork(ClientExtension):
    identifier = EXTENSION

    def __init__(
        self, started: Callable[[WorkStarted], Awaitable[None]], finished: Callable[[WorkFinished], Awaitable[None]]
    ) -> None:
        self._started = started
        self._finished = finished

    def notifications(self) -> Sequence[NotificationBinding[Any]]:
        return [
            NotificationBinding(method=STARTED, params_type=WorkStarted, handler=self._started),
            NotificationBinding(method=FINISHED, params_type=WorkFinished, handler=self._finished),
        ]


def origin_meta(origin: Origin | None) -> RequestParamsMeta | None:
    """The `_meta` of a call made in `origin`'s conversation; None outside a run."""
    if origin is None:
        return None
    meta: RequestParamsMeta = {}
    meta[ORIGIN_META] = asdict(origin)
    return meta


def ended(server: str, finished: WorkFinished, trusted: bool) -> Ended:
    """The server's text is cleaned like its tools' results and said to be the server's; an untrusted server's is data
    from outside in the note the model reads (core/untrusted.py), so the run following it up is tainted."""
    text = strip_hidden(finished.text)
    notice = f"{'✅' if finished.ok else '⚠️'} {server}: {short(text, _NOTICE)}"
    outcome = "finished" if finished.ok else "failed"
    said = short(text, _NOTE) if trusted else untrusted.wrap(short(text, _NOTE), server)
    note = f"The MCP server {server} says its background work {finished.work} {outcome}: {said}"
    return Ended(f"mcp:{server}:{finished.work}", finished.ok, notice, note, finished.follow_up, plugin=server)
