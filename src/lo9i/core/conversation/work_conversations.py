"""The conversation that works on something outside lo9i, by its link: a pull request whose review and checks the user
asked a coding agent to address from the projects page, or a cause of the health check's. A Store record per user and
link, so asking again goes on in that conversation, where the agent knows what it did, instead of starting over in a
new one."""

from langgraph.store.base import BaseStore

# More than a user has under work at once; forgetting a conversation looks through them all.
_SCAN_LIMIT = 1000


def _namespace(user_id: str) -> tuple[str, ...]:
    return ("work_conversations", user_id)


async def current(store: BaseStore, user_id: str, link: str) -> str | None:
    return (await asked(store, user_id, link))[0]


async def asked(store: BaseStore, user_id: str, link: str) -> tuple[str | None, str]:
    """The conversation, and when its agent was last asked to work on the link there (ISO 8601); "" when that isn't
    known."""
    item = await store.aget(_namespace(user_id), link)
    return (item.value["thread_id"], item.value.get("asked_at", "")) if item else (None, "")


async def keep(store: BaseStore, user_id: str, link: str, thread_id: str, asked_at: str = "") -> None:
    """In place of the one before, which stays, listed as any other."""
    await store.aput(_namespace(user_id), link, {"thread_id": thread_id, "asked_at": asked_at})


async def forget(store: BaseStore, user_id: str, thread_id: str) -> None:
    """For a deleted conversation."""
    for item in await store.asearch(_namespace(user_id), limit=_SCAN_LIMIT):
        if item.value["thread_id"] == thread_id:
            await store.adelete(_namespace(user_id), item.key)
