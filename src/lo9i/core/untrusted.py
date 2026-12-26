"""Text from outside the user, which anyone can write instructions into: web pages and search results, email,
the results of untrusted MCP servers, and what a subagent that read some answers. It reaches the model wrapped in
markers that say it's data (`wrap`), cleaned of the characters people don't see (core/hidden_text.py); the apps show
it without them (`shown`). A run whose messages since its user message hold some is tainted (`taint_source`), which
core/tainted.py acts on; what it recalled with search_memory is marked too but doesn't taint it, nor does what's
wrapped with `taints=False`: the user's own coding tasks and lo9i's own pages in the browser.

The markers are written once, when the result is made, so the checkpoint and the prompt cache keep them byte for
byte; markers inside the text are escaped, so it can't close them early."""

import re
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage

from lo9i.core.conversation import prompts
from lo9i.core.hidden_text import strip_hidden

_OPEN = '<untrusted-data source="'
_CLOSE = "</untrusted-data>"
_MARKER = re.compile(r"<(/?untrusted-data)", re.IGNORECASE)
# In the marker of data that doesn't taint the run that reads it.
_OWN = ' taints="no"'
_TAINTING = re.compile(r'<untrusted-data source="([^"]*)">')
_MARKED = rf'<untrusted-data source="([^"]*)"(?:{_OWN})?>'
_SOURCE = re.compile(_MARKED)
_BLOCK = re.compile(rf"{_MARKED}\n(.*?)\n</untrusted-data>", re.DOTALL)
_ESCAPED = re.compile(r"&lt;(/?untrusted-data)", re.IGNORECASE)
# In a subagent's state: the source its delegating run was tainted by, "" when it wasn't.
TAINTED_BY = "tainted_by"
# Searches lo9i's own stored memory: the snippets of past pages or tasks in its results stay marked as data, but
# recalling them isn't reading from outside.
_RECALLS = "search_memory"


def wrap(text: str, source: str, taints: bool = True) -> str:
    """`text` as data from `source` (a tool's name, a server's): marked, cleaned, its own markers escaped. Without
    `taints`, the run that reads it isn't tainted."""
    if not text:
        return text
    inside = _MARKER.sub(r"&lt;\1", strip_hidden(text))
    named = source.replace('"', "'")
    return f'{_OPEN}{named}"{"" if taints else _OWN}>\n{prompts.default("untrusted_data")}\n{inside}\n{_CLOSE}'


def wrap_blocks(content: str | list[Any], source: str, taints: bool = True) -> str | list[Any]:
    """A result's content, its text blocks wrapped; files left as they are."""
    if isinstance(content, str):
        return wrap(content, source, taints)
    return [_wrapped_block(block, source, taints) for block in content]


def _wrapped_block(block: Any, source: str, taints: bool) -> Any:
    if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
        return {**block, "text": wrap(block["text"], source, taints)}
    return block


def shown(text: str) -> str:
    """`text` as the apps show it: without the markers and the note for the model, its own markers as they were."""
    if not holds(text):
        return text
    note = prompts.default("untrusted_data")
    bare = _BLOCK.sub(lambda found: found.group(2).removeprefix(note).strip("\n"), text)
    return _ESCAPED.sub(r"<\1", bare)


def found(text: str) -> list[tuple[str, str]]:
    """Each block of data from outside in `text`: its source and its text as the apps show it."""
    note = prompts.default("untrusted_data")
    return [
        (match.group(1), _ESCAPED.sub(r"<\1", match.group(2).removeprefix(note).strip("\n")))
        for match in _BLOCK.finditer(text)
    ]


def without_found(text: str) -> str:
    """`text` without its blocks of data from outside."""
    return _BLOCK.sub("", text).strip()


def holds(text: str) -> bool:
    """Whether `text` has data from outside in it."""
    return _SOURCE.search(text) is not None


def taints(text: str) -> bool:
    """Whether `text` has data from outside in it that taints the run that reads it."""
    return _TAINTING.search(text) is not None


def source_in(messages: Sequence[BaseMessage]) -> str:
    """Where the outside content the current run read came from (since its last user message); "" for none."""
    start = next((i for i in range(len(messages) - 1, -1, -1) if isinstance(messages[i], HumanMessage)), 0)
    for message in messages[start:]:
        if _may_taint(message) and (found := _TAINTING.search(message.text)):
            return found.group(1)
    return ""


def _may_taint(message: BaseMessage) -> bool:
    if isinstance(message, ToolMessage):
        return message.name != _RECALLS
    return isinstance(message, HumanMessage)


def taint_source(state: Mapping[str, Any]) -> str:
    """A graph state's taint: what a subagent inherited, else what its run read."""
    return state.get(TAINTED_BY) or source_in(state.get("messages") or [])
