"""What the model gets in a conversation, for the apps to show (read-only): a user message as it was received,
in its parts (conversation/received.py), and what applies to the whole conversation on its next run: its system
prompt section by section, built by the code an epoch builds it with (conversation/prompt.py) from the epoch's own
inputs, the plugins whose tools it loaded and the skills pinned to it."""

from dataclasses import dataclass, field

from langchain_core.messages import HumanMessage

from lo9i.core.agent.conversations import ConversationsMixin
from lo9i.core.agent.threads import ConversationError
from lo9i.core.anonymous import is_anonymous
from lo9i.core.conversation import pinned, prompt_edits, relevant
from lo9i.core.conversation.prompt import PromptSection, prompt_sections
from lo9i.core.conversation.received import OutsideData, ReceivedMessage, received
from lo9i.core.doctor.context import part_label
from lo9i.core.i18n import Texts, said
from lo9i.core.identity import load_name
from lo9i.core.memoryless import loadable

__all__ = ["ContextSection", "ConversationContext", "LoadedPlugin", "OutsideData", "ReceivedMessage"]


@dataclass
class ContextSection:
    part: str
    name: str
    text: str


@dataclass
class LoadedPlugin:
    name: str
    tools: list[str]


@dataclass
class ConversationContext:
    sections: list[ContextSection]
    # The sections join into `system_prompt`. False: something they're built from changed since the conversation's
    # prompt was (memory, a skill, an account): the model gets `system_prompt` until its next epoch.
    current: bool
    # Exactly what the model gets; a new conversation's, as its first message would build it.
    system_prompt: str
    loaded: list[LoadedPlugin] = field(default_factory=list)
    pinned: list[str] = field(default_factory=list)


class ConversationContextMixin(ConversationsMixin):
    async def received_message(self, thread_id: str, message_id: str) -> ReceivedMessage:
        """A user message of the conversation as the model received it. Raises ConversationError without one."""
        for message in await self._messages_and_answering(thread_id):
            if isinstance(message, HumanMessage) and message.id == message_id:
                return received(message)
        raise ConversationError(said("No such message in this conversation."))

    async def conversation_context(self, user_id: str, thread_id: str, t: Texts) -> ConversationContext:
        state = (await self._graph.aget_state({"configurable": {"thread_id": thread_id}})).values
        sections = await self._sections(user_id, thread_id, state)
        built = "\n\n".join(s.text for s in sections)
        stored = state.get("system_prompt") or built
        catalog = state.get("plugin_tools") or {}
        return ConversationContext(
            sections=[ContextSection(s.part, t(part_label(s.part)), s.text) for s in sections],
            current=built == stored,
            system_prompt=stored,
            loaded=[LoadedPlugin(name, list(catalog.get(name, []))) for name in state.get("loaded_plugins", [])],
            pinned=list(state.get("pinned_skills", [])),
        )

    async def _sections(self, user_id: str, thread_id: str, state: dict) -> list[PromptSection]:
        """As the conversation's epoch built its prompt; a new conversation's, as its first message would."""
        store = self._storage.store
        texts = await prompt_edits.current()
        if not state.get("system_prompt"):
            plugin_tools = loadable(self._plugin_tools.catalog(), thread_id)
            chosen = await pinned.load(store, user_id, thread_id)
            name = await load_name(store)
            return await prompt_sections(
                store, user_id, name, "", chosen, texts, plugin_tools, anonymous=is_anonymous(thread_id)
            )
        epoch = state.get("messages", [])[state.get("epoch_start", 0) :]
        brought = await relevant.kept(store, user_id, thread_id, epoch)
        name = state.get("assistant_name") or await load_name(store)
        return await prompt_sections(
            store,
            user_id,
            name,
            state.get("epoch_summary", ""),
            state.get("pinned_skills", []),
            texts,
            state.get("plugin_tools", {}),
            brought,
            is_anonymous(thread_id),
        )
