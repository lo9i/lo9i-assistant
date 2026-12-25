"""What a channel's chat does with what the user sends there. A new message goes to the inbox, which
routes it to the conversation it continues or a new one (core/conversation/dispatch_nodes.py); a reply to a
message goes on in that message's conversation; after /clear, the next message starts a new conversation; after
/anon, messages go to an anonymous one (core/anonymous.py);
while the conversation the channel last wrote in is handed to a coding agent, messages go on there; /pin and
/unpin change the skills pinned to a conversation, and an agent's command hands one over. A button answers
what its message's run waits for, or sends a reply's choice as the user's message (answers.py). Each run is
shown in the chat it came from (turn.py), through the channel's process, its first reply tagged with a short
name of the conversation; every message sent there is kept with its conversation (threads.py), so replying to
it goes on there. A run the daemon starts on its own in a conversation the channel was on (a coding task, a
follow-up on background work: daemon/queued.py) shows in the user's own chat there the same way (`mirror`)."""

import asyncio
import logging
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable, Coroutine, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from lo9i.core.agent.handoffs import Agent, AgentFolders, Handoff, HandoffError
from lo9i.core.agent.session import Session
from lo9i.core.agent.speech import AudioFormat
from lo9i.core.attachments import Attachment
from lo9i.core.channels.chat.answers import Pick, parse_pick
from lo9i.core.channels.chat.approvals import parse_decision, parse_job_decision
from lo9i.core.channels.chat.port import OWN_CHAT, Buttons, ChatLimits, ChatPort, Operations, RemoteChat
from lo9i.core.channels.chat.questions import (
    Press,
    answered_text,
    choices,
    parse_press,
    question_buttons,
    question_text,
)
from lo9i.core.channels.chat.turn import ChatTurn
from lo9i.core.config import settings
from lo9i.core.conversation.dispatch_nodes import NEW_TITLE
from lo9i.core.conversation.held import CHAT, HeldRun, Origin
from lo9i.core.events import ApprovalRequired, Dispatched, Event, is_question
from lo9i.core.i18n import Texts, translatable
from lo9i.core.outbox import DeliveryError
from lo9i.core.skills.store import SkillError
from lo9i.core.speech.synthesizer import SynthesisError

logger = logging.getLogger(__name__)

# How many message ids a channel's chats remember, to run a message sent again only once.
_TAKEN_KEPT = 2000

_ANONYMOUS = translatable(
    "Your next messages here go to an anonymous conversation: it starts without your profile, saved facts or past "
    "conversations, and nothing in it is remembered. /clear ends and deletes it, and so do {minutes} minutes without "
    "activity. This chat app keeps its own copy of the messages."
)

GREETING = translatable(
    "Hi! Send me a message, a voice note, a photo or a document. Each topic gets a conversation of its own: "
    "a new message goes on in the one it's about, or starts one, and replying to one of my messages goes on "
    "in its conversation. /clear starts a new conversation with your next message, and /anon an anonymous one."
)


class Conversations(Protocol):
    """The service calls a channel's chat needs."""

    async def inbox_thread(self, user_id: str) -> str: ...
    async def new_thread(self, user_id: str) -> str: ...
    async def channel_thread(self, user_id: str, channel: str) -> str: ...
    async def channel_wrote(self, user_id: str, channel: str, thread_id: str) -> None: ...
    async def channel_wants_new(self, user_id: str, channel: str) -> None: ...
    async def channel_goes_anonymous(self, user_id: str, channel: str) -> None: ...
    async def channel_anonymous(self, user_id: str, channel: str) -> str | None: ...
    async def channel_new_thread(self, user_id: str, channel: str) -> str | None: ...
    async def channel_takes_new(self, user_id: str, channel: str) -> str | None: ...
    async def chat_message_thread(self, user_id: str, channel: str, chat: str, message: str) -> str | None: ...
    async def chat_messages_in(
        self, user_id: str, channel: str, chat: str, messages: list[str], thread_id: str
    ) -> None: ...
    async def chat_tag(self, user_id: str, thread_id: str, text: str = "") -> str: ...
    def send(self, session: Session, text: str, attachments: Sequence[Attachment] = ()) -> AsyncIterator[Event]: ...
    def run_held(self, session: Session, run: HeldRun) -> AsyncIterator[Event]: ...
    def send_dispatched(self, session: Session, dispatch_id: str) -> AsyncIterator[Event]: ...
    def resume(self, session: Session, decisions: dict[str, dict[str, Any]]) -> AsyncIterator[Event]: ...
    async def pending_approvals(self, thread_id: str) -> list[ApprovalRequired]: ...
    async def offered_choices(self, thread_id: str) -> list[str]: ...
    async def texts(self) -> Texts: ...
    async def conversation_agent(self, user_id: str, thread_id: str) -> Handoff | None: ...
    async def speaks_reply(self, after_voice_message: bool) -> bool: ...
    async def speak(self, text: str, audio_format: AudioFormat = "wav", voice: str = "") -> bytes: ...
    async def agents(self) -> list[Agent]: ...
    async def hand_conversation(self, user_id: str, thread_id: str, command: str, folder: str) -> Handoff: ...
    async def take_back_conversation(self, user_id: str, thread_id: str) -> None: ...
    async def agent_folders(self, user_id: str) -> AgentFolders: ...
    async def pinned_skills(self, user_id: str, thread_id: str) -> list[str]: ...
    async def pin_skill(self, user_id: str, thread_id: str, name: str) -> list[str]: ...
    async def unpin_skill(self, user_id: str, thread_id: str, name: str) -> list[str]: ...
    async def merge_into_home(self, user_id: str, thread_id: str, dispatch_id: str) -> str | None: ...


class Runs(Protocol):
    def follow(
        self,
        channel: str,
        thread_id: str,
        events: AsyncIterator[Event],
        text: str,
        brief: str = "",
        held: str = "",
        carried: str = "",
    ) -> AsyncIterator[Event]:
        """Runs `events` where every client sees it (the daemon's runs) and yields them as they come; `brief`:
        the agent `text` is a coding task for, `held`, the id of a run kept while an update installed, and
        `carried`, the quick exchange the inbox carried with a message it sent on, as the run is announced."""
        ...


class JobAnswers(Protocol):
    def answer(self, interrupt_id: str, decision: dict[str, Any], channel: str = ...) -> bool: ...


class Channels(Operations, Protocol):
    def limits(self, channel: str) -> ChatLimits: ...


class ChannelChats:
    def __init__(self, conversations: Conversations, runs: Runs, channels: Channels, jobs: JobAnswers) -> None:
        self._conversations = conversations
        self._runs = runs
        self._channels = channels
        self._jobs = jobs
        self._tasks: set[asyncio.Task[None]] = set()
        # The ids of the messages taken lately, by channel and chat: a channel sends one again when it couldn't
        # tell that the daemon took it (its connection dropped while sending), and it's run only once.
        self._taken: OrderedDict[tuple[str, str, str], None] = OrderedDict()

    async def message(
        self,
        channel: str,
        chat: str,
        text: str,
        attachments: Sequence[Attachment],
        voice: bool,
        reply_to: str = "",
        message: str = "",
    ) -> None:
        """Runs the message and shows it in `chat`, then speaks the reply when Settings → Audio says so.
        `voice`: the user's message was a voice note. `reply_to`: the id of the message it replies to;
        `message`: its own id, kept with the conversation it goes to. A message with the id of one taken before
        is left alone: the channel sent it again."""
        if message and not self._first_time(channel, chat, message):
            logger.info("Left alone a message %s sent again (%s)", channel, message)
            return
        if message and await self._conversations.chat_message_thread(settings.owner_id, channel, chat, message):
            logger.info("Left alone a message %s sent again after it was answered (%s)", channel, message)
            return
        where = _Chat(self._channels, channel, chat, await self._conversations.texts(), message, voice)
        thread_id = await self._thread_for(where, reply_to)
        await self._answer(where, thread_id, lambda s: self._conversations.send(s, text, attachments), text)

    def _first_time(self, channel: str, chat: str, message: str) -> bool:
        """Checked before anything is awaited, so the same message sent twice at once is still run once."""
        key = (channel, chat, message)
        if key in self._taken:
            return False
        self._taken[key] = None
        while len(self._taken) > _TAKEN_KEPT:
            self._taken.popitem(last=False)
        return True

    async def replay(self, run: HeldRun) -> None:
        """Runs what the user sent in a chat while an update installed (`held.CHAT`), kept until now
        (core/conversation/held.py), and shows it there as it would have been then."""
        data, texts = run.origin.data, await self._conversations.texts()
        where = _Chat(self._channels, run.channel, str(data["chat"]), texts, str(data["message"]), bool(data["voice"]))
        start = lambda s: self._conversations.run_held(s, run)  # noqa: E731
        await self._answer(where, run.thread_id, start, run.text, run.brief, run.id)

    async def _answer(
        self,
        chat: "_Chat",
        thread_id: str,
        start: Callable[[Session], AsyncIterator[Event]],
        text: str,
        brief: str = "",
        held: str = "",
    ) -> None:
        """Shows the run, keeps the user's message with the conversation it went to, and speaks the reply when
        Settings → Audio says so."""
        turn = await self._show(chat, thread_id, start, text, brief=brief, held=held)
        if chat.message:
            owner = settings.owner_id
            await self._conversations.chat_messages_in(owner, chat.channel, chat.id, [chat.message], turn.thread_id)
        await self._speak(chat, turn.final_text, chat.voice)

    async def mirror(self, channel: str, thread_id: str, events: AsyncIterator[Event], text: str = "") -> None:
        """Shows in the user's own chat on `channel` a run the daemon started on its own in `thread_id`, a
        conversation the channel was on, as the apps show it: `events` are the run's, followed from its start, and
        `text` what it was started with, which names a conversation not tagged yet. Replying to it goes on there,
        and the channel's next message too."""
        where = _Chat(self._channels, channel, OWN_CHAT, await self._conversations.texts())
        owner = settings.owner_id
        tag = await self._conversations.chat_tag(owner, thread_id, text)
        port = _Recording(where.port, self._conversations, where, thread_id)
        await ChatTurn(port, self._channels.limits(channel), where.t, thread_id, tag).render(events)
        await self._conversations.channel_wrote(owner, channel, thread_id)

    async def press(self, channel: str, chat: str, message: str, text: str, data: str) -> None:
        """A button pressed on `message`, whose text is `text`."""
        where = _Chat(self._channels, channel, chat, await self._conversations.texts(), answers=message)
        thread_id = await self._conversations.chat_message_thread(settings.owner_id, channel, chat, message)
        thread_id = thread_id or await self._conversations.channel_thread(settings.owner_id, channel)
        await self._press(where, _Pressed(message, text, data, thread_id))

    def spawn(self, work: Coroutine[Any, Any, None]) -> None:
        """Runs a message or a press in the background: the channel's request answers at once, and what
        follows reaches the chat as operations. What fails is logged."""
        task = asyncio.create_task(_logged(work))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def command(self, channel: str, command: str, text: str = "", chat: str = "", reply_to: str = "") -> str:
        """/clear, /anon, /start, /pin, /unpin or an agent's command with what follows it, and what to answer.
        `chat` and `reply_to`: where it was sent and the message it replies to, when the channel has one (Telegram
        does, a Slack slash command doesn't)."""
        t = await self._conversations.texts()
        match command:
            case "clear":
                await self._conversations.channel_wants_new(settings.owner_id, channel)
                return t("Your next message starts a new conversation.")
            case "anon":
                await self._conversations.channel_goes_anonymous(settings.owner_id, channel)
                return t(_ANONYMOUS, minutes=settings.anonymous_idle_minutes)
            case "start":
                return t(GREETING)
            case "pin" | "unpin":
                thread_id = await self._pinned_in(channel, chat, reply_to)
                return await self._pin_command(t, thread_id, command, text.strip())
        agent = next((a for a in await self._conversations.agents() if a.command == command), None)
        if agent is None:
            return t("Unknown command /{command}.", command=command)
        thread_id = await self._pinned_in(channel, chat, reply_to)
        return await self._agent_command(t, channel, thread_id, agent, text.strip())

    async def _agent_command(self, t: Texts, channel: str, thread_id: str, agent: Agent, folder: str) -> str:
        """`/claude <folder>` hands `thread_id` to the agent (a new conversation when that's the inbox), and the
        channel's messages go on there, a /clear waiting dropped, until `/claude off` takes it back; alone it says
        how, with the folders used before (a chat has no folder picker)."""
        owner = settings.owner_id
        if folder == "off":
            await self._conversations.take_back_conversation(owner, thread_id)
            return t("The assistant answers again from your next message.")
        if not folder:
            return await self._how_to_hand(t, agent)
        if thread_id == await self._conversations.inbox_thread(owner):
            thread_id = await self._conversations.new_thread(owner)
        try:
            handoff = await self._conversations.hand_conversation(owner, thread_id, agent.command, folder)
        except HandoffError as e:
            return str(e)
        await self._conversations.channel_takes_new(owner, channel)
        await self._conversations.channel_wrote(owner, channel, thread_id)
        return t(
            "{agent} answers from your next message, working in {folder}. /{command} off brings the assistant back.",
            agent=handoff.name,
            folder=handoff.folder,
            command=agent.command,
        )

    async def _how_to_hand(self, t: Texts, agent: Agent) -> str:
        offered = await self._conversations.agent_folders(settings.owner_id)
        folders = [offered.workspace, *offered.recent]
        listed = "\n".join(f"/{agent.command} {folder}" for folder in folders)
        return t("Give {agent} a folder to work in, its full path:", agent=agent.name) + f"\n{listed}"

    async def _pinned_in(self, channel: str, chat: str, reply_to: str) -> str:
        """The conversation /pin, /unpin and an agent's command act on: the one of the message they reply to;
        the anonymous one it's in; after /clear, the new one the next message starts; else the one the channel last
        wrote in."""
        owner, conversations = settings.owner_id, self._conversations
        if chat and reply_to and (replied := await conversations.chat_message_thread(owner, channel, chat, reply_to)):
            return replied
        if (anonymous := await conversations.channel_anonymous(owner, channel)) is not None:
            return anonymous
        if (new := await conversations.channel_new_thread(owner, channel)) is not None:
            return new
        return await conversations.channel_thread(owner, channel)

    async def _pin_command(self, t: Texts, thread_id: str, command: str, skill: str) -> str:
        """`/pin <skill>` and `/unpin <skill>` change the skills pinned to `thread_id`, from its next message there
        (core/conversation/pinned.py); `/pin` alone lists them. Not the inbox's: it sends messages on, so a pin
        there would hold for quick answers only."""
        owner = settings.owner_id
        if thread_id == await self._conversations.inbox_thread(owner):
            return t(
                "Skills are pinned to a conversation, and your last message was answered in the inbox. "
                "Reply to one of my messages in the conversation you want, then pin."
            )
        tag = await self._conversations.chat_tag(owner, thread_id) or t("the new conversation")
        if command == "unpin":
            return await self._unpin(t, thread_id, tag, skill)
        return await self._pin(t, thread_id, tag, skill)

    async def _pin(self, t: Texts, thread_id: str, tag: str, skill: str) -> str:
        owner = settings.owner_id
        if not skill:
            pinned = await self._conversations.pinned_skills(owner, thread_id)
            if not pinned:
                return t("No skills pinned in [{tag}]: /pin <skill>.", tag=tag)
            return t("Pinned in [{tag}]: {skills}.", tag=tag, skills=", ".join(pinned))
        try:
            await self._conversations.pin_skill(owner, thread_id, skill)
        except SkillError as e:
            return str(e)
        return t("Pinned {skill} to [{tag}], from your next message there.", skill=skill, tag=tag)

    async def _unpin(self, t: Texts, thread_id: str, tag: str, skill: str) -> str:
        if not skill:
            return t("Which skill? /unpin <skill>.")
        await self._conversations.unpin_skill(settings.owner_id, thread_id, skill)
        return t("Unpinned {skill} from [{tag}], from your next message there.", skill=skill, tag=tag)

    async def _press(self, chat: "_Chat", pressed: "_Pressed") -> None:
        place = chat.channel.capitalize()
        if job := parse_job_decision(pressed.data, place):
            await self._answer_job(chat, pressed, *job)
        elif press := parse_press(pressed.data):
            await self._answer_question(chat, pressed, press)
        elif decision := parse_decision(pressed.data, place):
            await self._answer_approval(chat, pressed, *decision)
        elif pick := parse_pick(pressed.data):
            await self._answer_choice(chat, pressed, pick)

    async def _answer_approval(self, chat: "_Chat", pressed: "_Pressed", interrupt_id: str, answer: dict) -> None:
        await chat.port.edit(pressed.message, pressed.text)
        await chat.port.send(chat.t("Approved.") if answer["approved"] else chat.t("Rejected."))
        await self._resume(chat, pressed.thread_id, {interrupt_id: answer})

    async def _answer_question(self, chat: "_Chat", pressed: "_Pressed", press: Press) -> None:
        """A toggle only redraws the buttons; a pick or Done answers and the run goes on."""
        request = await self._waiting(pressed.thread_id, press.interrupt_id, is_question)
        if request is None:
            await chat.port.edit(pressed.message, pressed.text)
            await chat.port.send(chat.t("This question isn't waiting for an answer any more."))
            return
        text = question_text(chat.t, request)
        if not press.answers:
            buttons = question_buttons(chat.t, press.interrupt_id, request, press.picked)
            await chat.port.edit(pressed.message, text, buttons=buttons)
            return
        picked = choices(request, press.picked)
        await chat.port.edit(pressed.message, text)
        await chat.port.send(answered_text(chat.t, picked))
        await self._resume(chat, pressed.thread_id, {press.interrupt_id: {"choices": picked}})

    async def _answer_choice(self, chat: "_Chat", pressed: "_Pressed", pick: Pick) -> None:
        """The choice goes as the user's message, while the reply it's on is still the conversation's last message.
        Either way its buttons go, its text kept (the reply's Markdown, as Slack gives it back)."""
        choice = pick.of(await self._conversations.offered_choices(pressed.thread_id))
        await chat.port.edit(pressed.message, pressed.text, markdown=True, keep_text=True)
        if choice is None:
            await chat.port.send(chat.t("Something came after that reply, so its answers are gone. Write yours."))
            return
        await chat.port.send(answered_text(chat.t, [choice]))
        send = lambda s: self._conversations.send(s, choice)  # noqa: E731
        await self._answer(chat, pressed.thread_id, send, choice)

    async def _answer_job(self, chat: "_Chat", pressed: "_Pressed", interrupt_id: str, answer: dict) -> None:
        """A request forwarded from a scheduled job's run or a background subagent (core/approvals.py): it continues on
        its own, nothing to show here."""
        await chat.port.edit(pressed.message, pressed.text)
        if not self._jobs.answer(interrupt_id, answer, chat.channel):
            await chat.port.send(chat.t("This request isn't waiting any more: it already went on without it."))
        elif answer["approved"]:
            await chat.port.send(chat.t("Approved. It goes on."))
        else:
            await chat.port.send(chat.t("Rejected. It goes on without it."))

    async def _thread_for(self, chat: "_Chat", reply_to: str) -> str:
        """Where a message goes: the conversation of the message it replies to; the anonymous one the channel is
        in; a new one after /clear; the
        conversation the channel last wrote in while it's handed to a coding agent; else the inbox."""
        owner, conversations = settings.owner_id, self._conversations
        if reply_to and (replied := await conversations.chat_message_thread(owner, chat.channel, chat.id, reply_to)):
            return replied
        if (anonymous := await conversations.channel_anonymous(owner, chat.channel)) is not None:
            return anonymous
        if (new := await conversations.channel_takes_new(owner, chat.channel)) is not None:
            return new
        last = await conversations.channel_thread(owner, chat.channel)
        if await conversations.conversation_agent(owner, last) is not None:
            return last
        return await conversations.inbox_thread(owner)

    async def _resume(self, chat: "_Chat", thread_id: str, decisions: dict[str, dict[str, Any]]) -> None:
        await self._show(chat, thread_id, lambda s: self._conversations.resume(s, decisions), "")

    async def _show(
        self,
        chat: "_Chat",
        thread_id: str,
        start: Callable[[Session], AsyncIterator[Event]],
        text: str,
        named: str = "",
        brief: str = "",
        held: str = "",
        carried: str = "",
    ) -> ChatTurn:
        """Shows the run in `thread_id`; when the inbox sent its message on, the run there instead, whose turn
        is returned. The channel has then last written in the conversation the turn ran in. `named` tags a
        conversation that isn't saved yet; `text` does otherwise. `brief`: the agent `text` is a coding task for,
        written by the assistant (core/conversation/briefs.py); `held`: the id of the run kept while an update
        installed that this one runs; `carried`: the quick exchange the inbox carried with the message it sent on
        here, which the apps show before it."""
        owner = settings.owner_id
        tag = await self._conversations.chat_tag(owner, thread_id, named or text)
        port = _Recording(chat.port, self._conversations, chat, thread_id)
        turn = ChatTurn(port, self._channels.limits(chat.channel), chat.t, thread_id, tag)
        await turn.render(self._run(chat, thread_id, start, text, brief, held, carried))
        if turn.dispatched:
            return await self._go_on(chat, turn.dispatched)
        await self._conversations.channel_wrote(owner, chat.channel, thread_id)
        return turn

    async def _go_on(self, chat: "_Chat", dispatched: Dispatched) -> ChatTurn:
        """To the conversation the inbox sent the message to, or a new one, where it's sent. A new one is
        tagged with the title work moved out of the inbox came with, else with the message's first words."""
        thread_id = dispatched.thread_id or await self._conversations.new_thread(settings.owner_id)
        send = lambda s: self._conversations.send_dispatched(s, dispatched.id)  # noqa: E731
        named = dispatched.title if dispatched.title != NEW_TITLE else dispatched.text
        turn = await self._show(
            chat, thread_id, send, dispatched.text, named, dispatched.brief, carried=dispatched.carried
        )
        if not dispatched.thread_id:
            await self._merged(chat, turn, dispatched.id)
        return turn

    async def _merged(self, chat: "_Chat", turn: ChatTurn, dispatch_id: str) -> None:
        """A new conversation whose one exchange used only a skill with a home goes on there instead
        (core/agent/skill_homes.py), and so does the chat."""
        owner = settings.owner_id
        home = await self._conversations.merge_into_home(owner, turn.thread_id, dispatch_id)
        if home is not None:
            turn.thread_id = home
            await self._conversations.channel_wrote(owner, chat.channel, home)

    async def _run(
        self,
        chat: "_Chat",
        thread_id: str,
        start: Callable[[Session], AsyncIterator[Event]],
        text: str,
        brief: str = "",
        held: str = "",
        carried: str = "",
    ) -> AsyncIterator[Event]:
        session = Session(settings.owner_id, chat.channel, thread_id, chat.origin())
        async for event in self._runs.follow(chat.channel, thread_id, start(session), text, brief, held, carried):
            yield event

    async def _waiting(
        self, thread_id: str, interrupt_id: str, kind: Callable[[dict[str, Any]], bool]
    ) -> dict[str, Any] | None:
        waiting = await self._conversations.pending_approvals(thread_id)
        return next((a.request for a in waiting if a.interrupt_id == interrupt_id and kind(a.request)), None)

    async def _speak(self, chat: "_Chat", reply: str, after_voice_message: bool) -> None:
        """Also sends the reply as a voice note when Settings → Audio says so and the channel can."""
        if not reply or not self._channels.limits(chat.channel).voice:
            return
        if not await self._conversations.speaks_reply(after_voice_message):
            return
        try:
            audio = await self._conversations.speak(reply, "ogg")
        except SynthesisError as e:
            await chat.port.send(f"⚠️ {e}")
            return
        await chat.port.voice(audio)


class _Chat:
    def __init__(
        self,
        channels: Channels,
        channel: str,
        chat: str,
        t: Texts,
        message: str = "",
        voice: bool = False,
        answers: str = "",
    ) -> None:
        """`answers`: the message what's sent here answers, when it isn't the user's `message` (the one whose
        button was pressed)."""
        self.channel = channel
        self.id = chat
        self.port: ChatPort = RemoteChat(channels, channel, chat, reply_to=answers or message)
        # The text shown there, in the language chosen.
        self.t = t
        # What the user sent there that's being answered: its id ("" for a button pressed), and whether it was a
        # voice note.
        self.message = message
        self.voice = voice

    def origin(self) -> Origin:
        """Kept with a run held while an update installs, so `replay` shows it here."""
        return Origin(CHAT, {"chat": self.id, "message": self.message, "voice": self.voice})


class _Recording:
    """The chat, keeping each message sent there with the conversation of the turn that sent it, so replying
    to it goes on there."""

    def __init__(self, port: ChatPort, conversations: Conversations, chat: _Chat, thread_id: str) -> None:
        self._port = port
        self._conversations = conversations
        self._chat = chat
        self._thread_id = thread_id

    async def send(self, text: str, *, markdown: bool = False, buttons: Buttons | None = None) -> str:
        message = await self._port.send(text, markdown=markdown, buttons=buttons)
        if message:
            owner, channel = settings.owner_id, self._chat.channel
            await self._conversations.chat_messages_in(owner, channel, self._chat.id, [message], self._thread_id)
        return message

    async def edit(
        self,
        message: str,
        text: str,
        *,
        markdown: bool = False,
        buttons: Buttons | None = None,
        keep_text: bool = False,
    ) -> None:
        await self._port.edit(message, text, markdown=markdown, buttons=buttons, keep_text=keep_text)

    async def typing(self) -> None:
        await self._port.typing()

    async def voice(self, ogg_opus: bytes) -> None:
        await self._port.voice(ogg_opus)


@dataclass(frozen=True)
class _Pressed:
    message: str
    # The pressed message's text, to show it again without its buttons.
    text: str
    data: str
    # The conversation of the message pressed on.
    thread_id: str


async def _logged(work: Coroutine[Any, Any, None]) -> None:
    """A channel that goes away mid-turn and doesn't come back in time (core/channels/hub.py, RECONNECT_SECONDS)
    stops showing it; the run goes on, and the apps show it."""
    try:
        await work
    except DeliveryError as e:
        logger.warning("A channel stopped showing a turn: %s", e)
    except Exception:
        logger.exception("A channel's chat failed")
