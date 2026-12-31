"""An index of the user's conversations, for listing and resuming them. One Store record per
conversation, under ("conversations", user_id). Scheduled job runs aren't listed. Anonymous ones (core/anonymous.py)
are kept apart, under ("anonymous_conversations", user_id), so nothing that goes over the user's conversations
(routing, titles, reviews, the search index) finds them."""

from dataclasses import asdict, dataclass, field
from uuid import uuid4

from langgraph.store.base import BaseStore

from lo9i.core.anonymous import is_anonymous

_SCAN_LIMIT = 1000
_TITLE_CHARS = 80


@dataclass
class Conversation:
    thread_id: str
    title: str
    started_at: str
    updated_at: str
    # Messages already summarized into memory, so leaving the conversation again only
    # summarizes what came after.
    archived_upto: int = 0
    # Whether the title was written by the model, rather than taken from the first message.
    titled: bool = False
    # The channels its messages came from (cli, web, telegram), in the order they were first used.
    channels: list[str] = field(default_factory=list)
    # What it's about (names, topics), written by the model with the title; a message in the inbox is
    # matched against them (core/conversation/related.py).
    tags: list[str] = field(default_factory=list)
    # Kept to read, never routed to: the home conversation from before the inbox (core/inbox.py).
    archived: bool = False
    # The skill it's the home of (core/conversation/skill_homes.py): titled after it, never retitled.
    home_of: str = ""
    # A reply came while nobody asked (an automatic check, core/conversation/checks.py) and the user hasn't opened it.
    unread: bool = False
    # Its run stopped for the user's answer (an approval, a question): set as the run ends, cleared as the next starts.
    waiting: bool = False
    # The page whose Ask card it was asked from (docs/ask-card.md): a plugin's, by its name, or one of Settings'
    # (`settings:<tab>`, core/settings_pages.py); "" for any other. It's that card's: the
    # apps leave it out of their lists of conversations, and no message is routed to it.
    page: str = ""
    # Whether it's the inbox (core/inbox.py). Set when listed, not stored.
    inbox: bool = False
    # Whether it's anonymous (core/anonymous.py). Its id says so; not stored.
    anonymous: bool = False

    def __post_init__(self) -> None:
        self.anonymous = is_anonymous(self.thread_id)


def namespace(user_id: str) -> tuple[str, ...]:
    return ("conversations", user_id)


def _kept_in(user_id: str, thread_id: str) -> tuple[str, ...]:
    return _anonymous(user_id) if is_anonymous(thread_id) else namespace(user_id)


def _anonymous(user_id: str) -> tuple[str, ...]:
    return ("anonymous_conversations", user_id)


def new_id(user_id: str) -> str:
    """A new conversation's id. It's saved, and listed, once it has a message."""
    return f"{user_id}:{uuid4().hex[:12]}"


def title_from(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= _TITLE_CHARS else line[: _TITLE_CHARS - 1] + "…"


async def load(store: BaseStore, user_id: str, thread_id: str) -> Conversation | None:
    item = await store.aget(_kept_in(user_id, thread_id), thread_id)
    return Conversation(**item.value) if item else None


async def save(store: BaseStore, user_id: str, conversation: Conversation) -> None:
    record = {k: v for k, v in asdict(conversation).items() if k not in ("inbox", "anonymous")}
    await store.aput(_kept_in(user_id, conversation.thread_id), conversation.thread_id, record)


async def recent(store: BaseStore, user_id: str) -> list[Conversation]:
    """Newest activity first, without the anonymous ones."""
    return await _listed(store, namespace(user_id))


async def anonymous(store: BaseStore, user_id: str) -> list[Conversation]:
    """The anonymous ones not deleted yet, newest activity first."""
    return await _listed(store, _anonymous(user_id))


async def _listed(store: BaseStore, kept_in: tuple[str, ...]) -> list[Conversation]:
    items = await store.asearch(kept_in, limit=_SCAN_LIMIT)
    return sorted((Conversation(**i.value) for i in items), key=lambda c: c.updated_at, reverse=True)


async def start_on_page(store: BaseStore, user_id: str, page: str, now: str) -> str:
    """A new conversation of the page (a plugin's, by its name, or `settings:<tab>`), titled after its first message
    once it has one. Returns its id."""
    made = Conversation(new_id(user_id), "", now, now, page=page)
    await save(store, user_id, made)
    return made.thread_id


async def mark_page(store: BaseStore, user_id: str, thread_id: str, plugin: str) -> None:
    """It's the plugin's page's. Nothing to mark for an unlisted one."""
    conversation = await load(store, user_id, thread_id)
    if conversation is not None:
        conversation.page = plugin
        await save(store, user_id, conversation)


async def set_title(store: BaseStore, user_id: str, thread_id: str, title: str, tags: list[str]) -> bool:
    """False for an empty title, an unknown conversation, an archived one or a skill's home, which keep their own."""
    conversation = await load(store, user_id, thread_id)
    if conversation is None or not title or conversation.archived or conversation.home_of:
        return False
    conversation.title, conversation.titled, conversation.tags = title_from(title), True, tags
    await save(store, user_id, conversation)
    return True


async def mark_unread(store: BaseStore, user_id: str, thread_id: str, unread: bool) -> bool:
    """False when it's unknown or already so."""
    conversation = await load(store, user_id, thread_id)
    if conversation is None or conversation.unread == unread:
        return False
    conversation.unread = unread
    await save(store, user_id, conversation)
    return True


async def mark_waiting(store: BaseStore, user_id: str, thread_id: str, waiting: bool) -> bool:
    """False when it's unlisted (a scheduled job's run) or already so."""
    conversation = await load(store, user_id, thread_id)
    if conversation is None or conversation.waiting == waiting:
        return False
    conversation.waiting = waiting
    await save(store, user_id, conversation)
    return True


async def remove(store: BaseStore, user_id: str, thread_id: str) -> None:
    await store.adelete(_kept_in(user_id, thread_id), thread_id)


async def still_active(store: BaseStore, user_id: str, thread_id: str, now: str) -> None:
    """Something ended there now. Nothing to do for an unlisted one."""
    conversation = await load(store, user_id, thread_id)
    if conversation is not None:
        conversation.updated_at = now
        await save(store, user_id, conversation)


async def mark_archived(store: BaseStore, user_id: str, thread_id: str, upto: int) -> None:
    """Messages before `upto` are summarized into memory. Nothing to mark for an unlisted conversation."""
    conversation = await load(store, user_id, thread_id)
    if conversation is not None:
        conversation.archived_upto = upto
        await save(store, user_id, conversation)


async def set_channels(store: BaseStore, user_id: str, thread_id: str, channels: list[str]) -> None:
    conversation = await load(store, user_id, thread_id)
    if conversation is not None:
        conversation.channels = channels
        await save(store, user_id, conversation)


async def archive(store: BaseStore, user_id: str, thread_id: str, title: str) -> None:
    """Keeps the conversation to read under `title`, out of routing. Nothing to do for an unlisted one."""
    conversation = await load(store, user_id, thread_id)
    if conversation is not None:
        conversation.title, conversation.titled, conversation.archived = title, True, True
        await save(store, user_id, conversation)


async def touch(store: BaseStore, user_id: str, thread_id: str, text: str, channel: str, now: str) -> None:
    """Record activity. A new conversation is titled after its first message."""
    conversation = await load(store, user_id, thread_id) or Conversation(thread_id, title_from(text), now, now)
    conversation.title = conversation.title or title_from(text)
    conversation.updated_at = now
    if channel not in conversation.channels:
        conversation.channels.append(channel)
    await save(store, user_id, conversation)
