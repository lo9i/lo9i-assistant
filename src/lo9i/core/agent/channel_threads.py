"""Conversations for chat channels (Telegram, Slack), which have no client to hold one: a new message goes
to the inbox, which routes it; a reply to a message goes on in that message's conversation; /clear sends the
next message to a new conversation, and /anon its messages to an anonymous one (core/channels/chat/threads.py).
Each reply is tagged with a short name
of its conversation, so the user sees where it went."""

from lo9i.core import conversations
from lo9i.core.agent.anonymous import AnonymousMixin
from lo9i.core.anonymous import is_anonymous
from lo9i.core.channels.chat import threads
from lo9i.core.conversations import Conversation

# A tag's longest: a conversation's first tag, or the start of its title.
_TAG_WORDS = 3
_TAG_CHARS = 30


class ChannelThreadsMixin(AnonymousMixin):
    async def chat_message_thread(self, user_id: str, channel: str, chat: str, message: str) -> str | None:
        """The conversation a message in the chat belongs to; None for one not kept."""
        return await threads.thread_of(self._storage.store, user_id, channel, chat, message)

    async def chat_messages_in(
        self, user_id: str, channel: str, chat: str, messages: list[str], thread_id: str
    ) -> None:
        """The chat's `messages` belong to `thread_id`: replying to one goes on there."""
        await threads.record(self._storage.store, user_id, channel, chat, messages, thread_id)

    async def channel_wants_new(self, user_id: str, channel: str) -> None:
        """The channel's /clear: its next message starts a new conversation. An anonymous one it was in ends."""
        await self._end_channels_anonymous(user_id, channel)
        await threads.want_new(self._storage.store, user_id, channel, await self.new_thread(user_id))

    async def channel_goes_anonymous(self, user_id: str, channel: str) -> None:
        """The channel's /anon: its messages go to a new anonymous conversation until its /clear, or until that one
        ends. One it was in ends now."""
        await self._end_channels_anonymous(user_id, channel)
        store = self._storage.store
        await threads.forget_new(store, user_id, channel)
        await threads.go_anonymous(store, user_id, channel, await self.new_anonymous_thread(user_id))

    async def channel_anonymous(self, user_id: str, channel: str) -> str | None:
        """The anonymous conversation the channel's messages go to; None when it isn't in one."""
        return await threads.anonymous_in(self._storage.store, user_id, channel)

    async def _end_channels_anonymous(self, user_id: str, channel: str) -> None:
        """The user asked for it on the channel, so it isn't told there."""
        store = self._storage.store
        if (thread_id := await threads.anonymous_in(store, user_id, channel)) is not None:
            await threads.leave_anonymous(store, user_id, channel)
            await self.end_anonymous(user_id, thread_id)

    async def channel_new_thread(self, user_id: str, channel: str) -> str | None:
        """The new conversation the channel's /clear started, which its next message goes to; None when none waits."""
        store = self._storage.store
        new = await threads.new_waiting(store, user_id, channel)
        if new == "":
            new = await self.new_thread(user_id)
            await threads.want_new(store, user_id, channel, new)
        return new

    async def channel_takes_new(self, user_id: str, channel: str) -> str | None:
        """The new conversation the channel's /clear started, for this message, which no longer waits for it; None
        when none did."""
        new = await self.channel_new_thread(user_id, channel)
        if new is not None:
            await threads.forget_new(self._storage.store, user_id, channel)
        return new

    async def chat_tag(self, user_id: str, thread_id: str, text: str = "") -> str:
        """A short name for the conversation, shown with the replies in a chat: "anonymous", "inbox", its first tag, or
        the start of its title; for one that isn't saved yet, the start of `text`, its first message."""
        if is_anonymous(thread_id):
            return "anonymous"
        if thread_id == await self.inbox_thread(user_id):
            return "inbox"
        conversation = await conversations.load(self._storage.store, user_id, thread_id)
        return _short(_name(conversation) if conversation else text)


def _name(conversation: Conversation) -> str:
    return conversation.tags[0] if conversation.tags else conversation.title


def _short(name: str) -> str:
    words = " ".join(name.split()[:_TAG_WORDS])
    return words if len(words) <= _TAG_CHARS else words[: _TAG_CHARS - 1] + "…"
