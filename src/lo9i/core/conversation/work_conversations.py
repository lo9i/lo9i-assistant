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
    item = await store.aget(_namespace(user_id), link)
    return item.value["thread_id"] if item else None


async def keep(store: BaseStore, user_id: str, link: str, thread_id: str) -> None:
    """In place of the one before, which stays, listed as any other."""
    await store.aput(_namespace(user_id), link, {"thread_id": thread_id})


async def forget(store: BaseStore, user_id: str, thread_id: str) -> None:
    """For a deleted conversation."""
    for item in await store.asearch(_namespace(user_id), limit=_SCAN_LIMIT):
        if item.value["thread_id"] == thread_id:
            await store.adelete(_namespace(user_id), item.key)
