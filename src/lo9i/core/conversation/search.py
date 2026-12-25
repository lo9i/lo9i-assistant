"""Full-text search over every conversation (SQLite FTS5): what the user and the assistant wrote, and what
tools answered.

The checkpoints keep messages as serialized state, which SQLite can't search, so each finished run
adds its new messages here as plain text: the user's words without turn headers, and the
assistant's replies. Tool outputs go in a table of their own (the assistant's, a subagent's and a
handed-off agent's), so they never crowd out what was said, nor make a conversation match the search box
for words only a page it read had. Each conversation records how many of its messages are indexed in
each, so a run that wasn't indexed is caught up by the next one, and conversations indexed before tool
outputs were are caught up at start. Each tool output keeps the call it came from (and its place among a call's
steps), and each message its place in the conversation, so the agent can read either whole
(core/conversation/past_outputs.py), past what's indexed of it.
"""

import asyncio
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

import aiosqlite
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from lo9i.core import subagent_steps, untrusted
from lo9i.core.anonymous import is_anonymous
from lo9i.core.conversation.display import agent_tool_calls, shown
from lo9i.core.conversation.turn_header import sent_at

# unicode61 with diacritics removed, so "camion" finds "camión".
_TOOL_OUTPUTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS tool_output_search USING fts5(
    text,
    user_id UNINDEXED,
    thread_id UNINDEXED,
    tool UNINDEXED,
    at UNINDEXED,
    call_id UNINDEXED,
    step UNINDEXED,
    outside UNINDEXED,
    tokenize = 'unicode61 remove_diacritics 2'
)
"""
_MESSAGES = """
CREATE VIRTUAL TABLE IF NOT EXISTS message_search USING fts5(
    text,
    user_id UNINDEXED,
    thread_id UNINDEXED,
    role UNINDEXED,
    at UNINDEXED,
    position UNINDEXED,
    tokenize = 'unicode61 remove_diacritics 2'
)
"""
_SCHEMA = f"""
{_MESSAGES};
{_TOOL_OUTPUTS};
CREATE TABLE IF NOT EXISTS message_search_progress (
    thread_id TEXT PRIMARY KEY,
    indexed_upto INTEGER NOT NULL,
    tools_indexed_upto INTEGER NOT NULL DEFAULT 0
);
"""
_TOOLS_PROGRESS = "tools_indexed_upto"
# The columns added since tool outputs were first indexed: an index without one is made again (_add_columns).
_ADDED_COLUMNS = {"call_id", "outside"}
# Likewise for messages, which keep their place in the conversation.
_ADDED_MESSAGE_COLUMNS = {"position"}

# Words around each match shown in a result.
_SNIPPET_WORDS = 32
# What's indexed of a message as shown: not tool calls, nor a quick exchange carried from the inbox, which
# the inbox's own messages already are.
_SAID = {"user", "assistant", "thinking", "brief"}
# The most of one tool output indexed: a page or a log past this is rarely searched for its end, and the index
# would grow by every page read.
_MAX_TOOL_OUTPUT = 20_000
# Tools whose outputs copy what's kept elsewhere: the search's own results, a skill's instructions, a list of
# tools.
_COPIES = {"search_memory", "use_skill", "list_skills", "load_tools"}


@dataclass(frozen=True)
class Found:
    thread_id: str
    # user | assistant, or for a tool output the tool's name.
    role: str
    # Local time of the turn ("2026-09-30 14:05"), from its turn header; empty when it had none.
    at: str
    snippet: str
    # A tool output: the call it came from, and its place (from 0) among the call's steps when it's one of them (a
    # subagent's, a task's); "" when it can't be read whole (a handed-off agent's reply without an id).
    call_id: str = ""
    step: int | None = None
    # A tool output that was data from outside (core/untrusted.py): its snippet is data too.
    outside: bool = False
    # A message: its place (from 0) among the conversation's messages, which read_message reads it by.
    position: int | None = None


@dataclass(frozen=True)
class _Row:
    # user | assistant, or the tool's name.
    role: str
    text: str
    at: str = ""
    call_id: str = ""
    step: int | None = None
    outside: bool = False
    position: int | None = None


@dataclass(frozen=True)
class _Progress:
    said: int
    tools: int


class MessageIndex:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn
        # Runs in different conversations index at the same time, on this one connection; each
        # transaction holds it, so none begins inside another.
        self._lock = asyncio.Lock()

    async def setup(self) -> None:
        await self._conn.executescript(_SCHEMA)
        await self._add_tools_progress()
        await self._add_columns()
        await self._add_message_columns()

    async def _add_tools_progress(self) -> None:
        """To a progress table from before tool outputs were indexed: 0 for each conversation, so the catch-up at
        start indexes their tool outputs."""
        async with self._conn.execute("PRAGMA table_info(message_search_progress)") as cursor:
            columns = {row[1] for row in await cursor.fetchall()}
        if _TOOLS_PROGRESS not in columns:
            await self._conn.execute(
                f"ALTER TABLE message_search_progress ADD COLUMN {_TOOLS_PROGRESS} INTEGER NOT NULL DEFAULT 0"
            )

    async def _add_columns(self) -> None:
        """A tool output table from before outputs kept their calls, or whether they were data from outside, is made
        again, empty, and every conversation's outputs are indexed again by the catch-up at start: FTS5 tables take
        no new columns."""
        async with self._conn.execute("PRAGMA table_info(tool_output_search)") as cursor:
            columns = {row[1] for row in await cursor.fetchall()}
        if columns >= _ADDED_COLUMNS:
            return
        await self._conn.execute("BEGIN")
        try:
            await self._conn.execute("DROP TABLE tool_output_search")
            await self._conn.execute(_TOOL_OUTPUTS)
            await self._conn.execute(f"UPDATE message_search_progress SET {_TOOLS_PROGRESS} = 0")
        except BaseException:
            await self._conn.execute("ROLLBACK")
            raise
        await self._conn.execute("COMMIT")

    async def _add_message_columns(self) -> None:
        """A message table from before messages kept their place is made again, empty, and every conversation's
        messages are indexed again by the catch-up at start."""
        async with self._conn.execute("PRAGMA table_info(message_search)") as cursor:
            columns = {row[1] for row in await cursor.fetchall()}
        if columns >= _ADDED_MESSAGE_COLUMNS:
            return
        await self._conn.execute("BEGIN")
        try:
            await self._conn.execute("DROP TABLE message_search")
            await self._conn.execute(_MESSAGES)
            await self._conn.execute("UPDATE message_search_progress SET indexed_upto = 0")
        except BaseException:
            await self._conn.execute("ROLLBACK")
            raise
        await self._conn.execute("COMMIT")

    async def add(self, user_id: str, thread_id: str, messages: Sequence[BaseMessage]) -> int:
        """Indexes the messages and tool outputs not indexed yet; `messages` is the conversation's whole
        history. Returns how many were added: none of an anonymous conversation's."""
        if is_anonymous(thread_id):
            return 0
        async with self._lock:
            progress = await self._indexed_upto(thread_id)
            said, outputs = _rows(messages, progress.said, _said), _rows(messages, progress.tools, _outputs)
            await self._conn.execute("BEGIN")
            try:
                await self._write(user_id, thread_id, said, outputs, len(messages))
            except BaseException:
                await self._conn.execute("ROLLBACK")
                raise
            await self._conn.execute("COMMIT")
        return len(said) + len(outputs)

    async def _write(self, user_id: str, thread_id: str, said: list[_Row], outputs: list[_Row], upto: int) -> None:
        await self._conn.executemany(
            "INSERT INTO message_search (text, user_id, thread_id, role, at, position) VALUES (?, ?, ?, ?, ?, ?)",
            [(r.text, user_id, thread_id, r.role, r.at, r.position) for r in said],
        )
        await self._conn.executemany(
            "INSERT INTO tool_output_search (text, user_id, thread_id, tool, at, call_id, step, outside) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(r.text, user_id, thread_id, r.role, r.at, r.call_id, r.step, int(r.outside)) for r in outputs],
        )
        await self._conn.execute(
            f"INSERT INTO message_search_progress (thread_id, indexed_upto, {_TOOLS_PROGRESS}) VALUES (?, ?, ?) "
            f"ON CONFLICT (thread_id) DO UPDATE SET indexed_upto = excluded.indexed_upto, "
            f"{_TOOLS_PROGRESS} = excluded.{_TOOLS_PROGRESS}",
            (thread_id, upto, upto),
        )

    async def search(self, user_id: str, query: str, limit: int) -> list[Found]:
        """What the user and the assistant wrote, the best matches first. Any of the query's words matches;
        messages with more of them, and rarer ones, rank higher."""
        return await self._search("message_search", "role, at, '', NULL, 0, position", user_id, query, limit)

    async def search_tool_outputs(self, user_id: str, query: str, limit: int) -> list[Found]:
        """What tools answered, ranked as `search` ranks messages; each found with its tool's name as its role, and
        its call."""
        return await self._search("tool_output_search", "tool, at, call_id, step, outside, NULL", user_id, query, limit)

    async def _search(self, table: str, columns: str, user_id: str, query: str, limit: int) -> list[Found]:
        """`columns`: the role, the time, the call, the step, whether it was data from outside and the message's place,
        in that order."""
        match = _match(query)
        if not match:
            return []
        sql = (
            f"SELECT thread_id, {columns}, snippet({table}, 0, '', '', '…', {_SNIPPET_WORDS}) "
            f"FROM {table} WHERE {table} MATCH ? AND user_id = ? ORDER BY rank LIMIT ?"
        )
        async with self._conn.execute(sql, (match, user_id, limit)) as cursor:
            rows = await cursor.fetchall()
        return [
            Found(thread_id, role, at, snippet, call_id, step, bool(outside), position)
            for thread_id, role, at, call_id, step, outside, position, snippet in rows
        ]

    async def has_tool_output(self, user_id: str, thread_id: str, call_id: str, step: int | None) -> bool:
        """Whether the user's conversation has that tool output indexed, as search found it."""
        sql = (
            "SELECT 1 FROM tool_output_search WHERE user_id = ? AND thread_id = ? AND call_id = ? AND step IS ? LIMIT 1"
        )
        async with self._conn.execute(sql, (user_id, thread_id, call_id, step)) as cursor:
            return await cursor.fetchone() is not None

    async def has_conversation(self, user_id: str, thread_id: str) -> bool:
        """Whether the user's conversation has messages indexed, so its messages may be read whole."""
        sql = "SELECT 1 FROM message_search WHERE user_id = ? AND thread_id = ? LIMIT 1"
        async with self._conn.execute(sql, (user_id, thread_id)) as cursor:
            return await cursor.fetchone() is not None

    async def threads_with(self, user_id: str, text: str) -> list[str]:
        """The conversations with a message holding every word of `text`, each as the start of a word, so a
        search box finds them as it's typed ("hack" finds "Hacker News")."""
        match = _match_all_prefixes(text)
        if not match:
            return []
        sql = "SELECT DISTINCT thread_id FROM message_search WHERE message_search MATCH ? AND user_id = ?"
        async with self._conn.execute(sql, (match, user_id)) as cursor:
            return [thread_id for (thread_id,) in await cursor.fetchall()]

    async def first_user_messages(self, user_id: str, thread_ids: Sequence[str]) -> dict[str, str]:
        """Each conversation's first user message, as indexed; one not indexed yet is left out."""
        if not thread_ids:
            return {}
        marks = ", ".join("?" for _ in thread_ids)
        sql = (
            "SELECT thread_id, text FROM message_search WHERE rowid IN (SELECT min(rowid) FROM message_search "
            f"WHERE user_id = ? AND role = 'user' AND thread_id IN ({marks}) GROUP BY thread_id)"
        )
        async with self._conn.execute(sql, (user_id, *thread_ids)) as cursor:
            return {thread_id: text for thread_id, text in await cursor.fetchall()}

    async def remove(self, thread_id: str) -> None:
        async with self._lock:
            await self._conn.execute("DELETE FROM message_search WHERE thread_id = ?", (thread_id,))
            await self._conn.execute("DELETE FROM tool_output_search WHERE thread_id = ?", (thread_id,))
            await self._conn.execute("DELETE FROM message_search_progress WHERE thread_id = ?", (thread_id,))

    async def old_tool_outputs(self, before: str) -> int:
        """Bytes of text of the tool outputs indexed from turns before `before` (a local day, "2026-08-18"). Those
        without a time are kept, as their age is unknown."""
        sql = "SELECT COALESCE(SUM(LENGTH(text)), 0) FROM tool_output_search WHERE at != '' AND at < ?"
        async with self._conn.execute(sql, (before,)) as cursor:
            row = await cursor.fetchone()
        return int(row[0]) if row else 0

    async def forget_tool_outputs(self, before: str) -> int:
        """Takes the tool outputs from turns before `before` out of the index, so it doesn't grow with every page read;
        what was said stays, and so do the checkpoints the outputs are read whole from. Returns how many went."""
        async with self._lock:
            cursor = await self._conn.execute("DELETE FROM tool_output_search WHERE at != '' AND at < ?", (before,))
            return cursor.rowcount

    async def _indexed_upto(self, thread_id: str) -> _Progress:
        sql = f"SELECT indexed_upto, {_TOOLS_PROGRESS} FROM message_search_progress WHERE thread_id = ?"
        async with self._conn.execute(sql, (thread_id,)) as cursor:
            row = await cursor.fetchone()
        return _Progress(int(row[0]), int(row[1])) if row else _Progress(0, 0)


def _rows(messages: Sequence[BaseMessage], start: int, texts: Callable[[BaseMessage], list[_Row]]) -> list[_Row]:
    """Rows for the messages from `start` on, each one's with the time of its turn. A reply takes the time of the
    user message before it, which may come before `start` (a run resumed after an approval)."""
    rows: list[_Row] = []
    at = ""
    for position, message in enumerate(messages):
        if isinstance(message, HumanMessage):
            at = sent_at(message) or at
        if position >= start:
            rows += [replace(row, at=at, position=position) for row in texts(message) if row.text.strip()]
    return rows


def _said(message: BaseMessage) -> list[_Row]:
    return [_Row(m.role, m.text) for m in shown([message]) if m.role in _SAID]


def _outputs(message: BaseMessage) -> list[_Row]:
    """Each tool's name and output, with its call: a tool's result with the steps a subagent or a task took for it,
    and a handed-off agent's calls in its reply with their own subagents' steps."""
    if isinstance(message, ToolMessage):
        call_id = message.tool_call_id
        steps = [_Row(s.name, s.output, call_id=call_id, step=i) for i, s in enumerate(subagent_steps.of(message))]
        found = [_Row(message.name or "tool", message.text, call_id=call_id), *steps]
    elif isinstance(message, AIMessage):
        calls = agent_tool_calls(message)
        found = [_Row(c.text, c.output, call_id=c.call_id) for c in calls]
        found += [_Row(s.name, s.output, call_id=c.call_id, step=i) for c in calls for i, s in enumerate(c.steps)]
    else:
        found = []
    return [_indexed(row) for row in found if row.role not in _COPIES]


def _indexed(row: _Row) -> _Row:
    """Data from outside is indexed without its markers and the note for the model, which every one has, and marked."""
    text = untrusted.shown(row.text)
    return replace(row, text=text[:_MAX_TOOL_OUTPUT], outside=untrusted.holds(row.text))


def _match(query: str) -> str:
    """Each word quoted, so punctuation and FTS5 keywords (AND, NEAR) in the query are plain words."""
    return " OR ".join(f'"{word}"' for word in re.findall(r"\w+", query))


def _match_all_prefixes(text: str) -> str:
    """Every word as a quoted prefix, which FTS5 joins with AND."""
    return " ".join(f'"{word}"*' for word in re.findall(r"\w+", text))
