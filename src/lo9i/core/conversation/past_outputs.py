"""Tool outputs and messages of past conversations whole, which search_memory finds only a snippet of
(core/conversation/search.py): read from the conversation's checkpoint as the apps load a tool call
(core/conversation/display.py), and only from a conversation the search index holds for that user, so a
conversation of someone else's isn't read; a tool output only when search holds it too, so one it leaves out (its
own results, a skill's instructions) isn't."""

from langchain_core.messages import BaseMessage
from langgraph.checkpoint.base import BaseCheckpointSaver

from lo9i.core.conversation.display import ShownCall, tool_call, tool_call_step
from lo9i.core.conversation.search import MessageIndex


class PastOutputs:
    def __init__(self, checkpointer: BaseCheckpointSaver, index: MessageIndex) -> None:
        self._checkpointer = checkpointer
        self._index = index

    async def read(self, user_id: str, thread_id: str, call_id: str, step: int | None) -> ShownCall | None:
        """The call, or its step at `step` (from 0), with its whole output; None when search has no such output."""
        if not await self._index.has_tool_output(user_id, thread_id, call_id, step):
            return None
        messages = await self._saved(thread_id)
        return tool_call(messages, call_id) if step is None else tool_call_step(messages, call_id, step)

    async def messages(self, user_id: str, thread_id: str) -> list[BaseMessage] | None:
        """The conversation's messages as kept, in order; None when search holds no conversation of the user's."""
        if not await self._index.has_conversation(user_id, thread_id):
            return None
        return await self._saved(thread_id)

    async def _saved(self, thread_id: str) -> list[BaseMessage]:
        saved = await self._checkpointer.aget_tuple({"configurable": {"thread_id": thread_id}})
        return list(saved.checkpoint["channel_values"].get("messages", [])) if saved else []
