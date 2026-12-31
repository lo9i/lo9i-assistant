"""Reading rows from a connection to lo9i.db that several tasks share.

The rows are fetched in the same step of the connection's thread as the query runs. With `conn.execute` and then
`cursor.fetchall()`, another task's write on that connection can run between the two, inside the read transaction the
open cursor holds: once another connection has committed since it began, SQLite fails that write at once with "database
is locked", whatever the busy timeout, since a write can't go on from an old snapshot."""

from collections.abc import Iterable
from typing import Any

import aiosqlite


async def rows(conn: aiosqlite.Connection, sql: str, values: Iterable[Any] = ()) -> list[aiosqlite.Row]:
    return list(await conn.execute_fetchall(sql, values))


async def first_row(conn: aiosqlite.Connection, sql: str, values: Iterable[Any] = ()) -> aiosqlite.Row | None:
    """The query's first row, None without any. Every row is fetched, so the query should give few."""
    found = await rows(conn, sql, values)
    return found[0] if found else None
