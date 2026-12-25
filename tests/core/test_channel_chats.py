"""What a channel's chat does with what the user sends: a new message goes to the inbox, which routes it,
a reply goes on in its message's conversation, /clear starts a new one; each run is shown in the chat it came
from with its conversation's tag, and buttons answer what their message's run waits for."""

import asyncio
from collections.abc import AsyncIterator

import pytest

from lo9i.core import conversations
from lo9i.core.agent import Session
from lo9i.core.approvals import RemoteApprovals
from lo9i.core.channels.chat.conversations import GREETING, ChannelChats
from lo9i.core.channels.chat.port import ChatLimits, Delivered
from lo9i.core.conversation import skill_homes
from lo9i.core.conversation.dispatch import FOLLOW_UP, QUICK, Pick
from lo9i.core.events import Done, Event, TextDelta
from lo9i.core.outbox import DeliveryError
from lo9i.core.skills import store
from tests.conftest import collect
from tests.core.test_handoffs import agent_plugin

_INSTANT = ChatLimits(edit_seconds=0)
_SOURCES = ["Google", "GitHub", "X"]


class _Runs:
    """Runs the events as they come; the daemon's runs also show them to every client. The fake model
    doesn't stream, so `say` stands for the text a reply streams."""

    def __init__(self, say: str = "", quiet_in: str = "") -> None:
        self.texts: list[str] = []
        self.briefs: list[str] = []
        self.held: list[str] = []
        self.carried: list[str] = []
        self._say = say
        # A conversation whose runs say nothing: the inbox, which sends a message on without a reply.
        self._quiet_in = quiet_in

    async def follow(
        self,
        channel,
        thread_id,
        events: AsyncIterator[Event],
        text: str,
        brief: str = "",
        held: str = "",
        carried: str = "",
    ):
        self.texts.append(text)
        self.briefs.append(brief)
        self.held.append(held)
        self.carried.append(carried)
        if self._say and thread_id != self._quiet_in:
            yield TextDelta(self._say)
        async for event in events:
            yield event


class _Channel:
    """The channel's process: records each operation and answers with a message id."""

    def __init__(self, limits: ChatLimits = _INSTANT) -> None:
        self.ops: list[tuple[str, dict]] = []
        self._limits = limits
        self.refuse = False

    async def operate(self, channel, kind, data):
        if self.refuse:
            raise DeliveryError("telegram isn't connected.")
        self.ops.append((kind, data))
        return Delivered(str(len(self.ops)) if kind == "send" else "")

    def limits(self, channel):
        return self._limits

    def sent(self) -> list[str]:
        return [data["text"] for kind, data in self.ops if kind == "send"]

    def last_sent(self) -> str:
        """The id the last message sent was given."""
        return str(max(i for i, (kind, _) in enumerate(self.ops, 1) if kind == "send"))

    def shown(self) -> list[str]:
        """The messages' texts as the chat shows them, edits included."""
        texts: dict[str, str] = {}
        for i, (kind, data) in enumerate(self.ops, 1):
            if kind in ("send", "edit"):
                texts[data.get("message", str(i)) if kind == "edit" else str(i)] = data["text"]
        return list(texts.values())

    def buttons(self) -> list[list[list[str]]]:
        return [data["buttons"] for kind, data in self.ops if kind == "send" and data["buttons"]]


@pytest.fixture
def channel() -> _Channel:
    return _Channel()


@pytest.fixture
def jobs() -> RemoteApprovals:
    return RemoteApprovals()


@pytest.fixture
def runs() -> _Runs:
    return _Runs()


@pytest.fixture
def chats(service, runs, channel, jobs) -> ChannelChats:
    return ChannelChats(service, runs, channel, jobs)


@pytest.fixture
def coding(isolated_settings, monkeypatch):
    monkeypatch.setattr("lo9i.core.config.settings.skills_dir", str(isolated_settings / "skills"))
    store.save("coding", "Programming help", "Run the tests before saying it works.")


async def test_a_message_runs_in_the_inbox_and_shows_in_its_chat(service, channel, jobs, script):
    script.reply("Hello from lo9i")
    await ChannelChats(service, _Runs(say="Hello"), channel, jobs).message("telegram", "42", "hi", [], voice=False)
    assert channel.sent() == ["[inbox] Hello …"]  # its draft, then the final version
    assert channel.ops[-1] == (
        "edit",
        {"chat": "42", "message": channel.last_sent(), "text": "[inbox] Hello", "markdown": True, "buttons": []},
    )
    assert all(data["chat"] == "42" for _, data in channel.ops)
    inbox = await service.inbox_thread("owner")
    assert [m.text for m in await service.conversation_messages(inbox)] == ["hi", "Hello from lo9i"]


async def test_a_question_toggles_its_buttons_and_done_answers_it(chats, channel, script):
    script.call("ask_user", question="Which sources?", options=_SOURCES, multiple=True).reply("Searching both.")
    await chats.message("telegram", "42", "look me up", [], voice=False)
    question = next((i, data) for i, (kind, data) in enumerate(channel.ops, 1) if kind == "send" and data["buttons"])
    on, data = str(question[0]), question[1]
    toggle_x = data["buttons"][2][1]
    await chats.press("telegram", "42", on, "Which sources?", toggle_x)
    redraw = channel.ops[-1]
    assert redraw[0] == "edit" and [b[0] for b in redraw[1]["buttons"]] == ["☐ Google", "☐ GitHub", "☑ X", "✅ Done"]
    await chats.press("telegram", "42", on, "Which sources?", redraw[1]["buttons"][-1][1])
    assert channel.sent()[-1] == "Picked: X."
    assert script.requests[-1][-1].content.endswith("The user picked: X.")


async def test_an_answered_question_is_said_to_be_gone(chats, channel):
    await chats.press("telegram", "42", "9", "Which sources?", "qp:nope:0")
    assert channel.ops[0] == (
        "edit",
        {"chat": "42", "message": "9", "text": "Which sources?", "markdown": False, "buttons": []},
    )
    assert channel.sent() == ["This question isn't waiting for an answer any more."]


async def test_the_inbox_sends_a_message_on_and_the_reply_is_tagged_with_where(
    dispatch, service, runs, channel, jobs, script, titles
):
    taxes = await service.new_thread("owner")
    titles.title, titles.tags = "The 2026 tax return", ["taxes"]
    script.reply("Started.")
    await collect(service.send(Session("owner", "web", taxes), "my taxes"))
    await asyncio.gather(*service._background)
    dispatch.picks.append(Pick(taxes, 0.9, ""))
    script.reply("On the taxes.")
    runs = _Runs(say="On the taxes.", quiet_in=await service.inbox_thread("owner"))
    await ChannelChats(service, runs, channel, jobs).message("telegram", "42", "what about my taxes?", [], voice=False)
    assert channel.shown() == ["[taxes] On the taxes."]
    assert runs.texts[-1] == "what about my taxes?"
    shown = [m.text for m in await service.conversation_messages(taxes)]
    assert shown == ["my taxes", "Started.", "what about my taxes?", "On the taxes."]
    assert await service.channel_thread("owner", "telegram") == taxes


async def test_a_message_the_inbox_moves_on_is_announced_with_the_exchange_it_carried(
    channel, jobs, script, service, inbox_answers
):
    inbox_answers.picks.extend([Pick(QUICK, 0.9, ""), Pick(FOLLOW_UP, 0.9, "")])
    runs = _Runs()
    chats = ChannelChats(service, runs, channel, jobs)
    script.reply("150 km.")
    await chats.message("telegram", "42", "how far is Rome from Florence?", [], voice=False)
    script.call("move_to_conversation").reply("Moved.").reply("Here's the plan.")
    await chats.message("telegram", "42", "ok, plan the whole trip", [], voice=False)
    # Every app following the run there shows the exchange before the message (daemon/runs.py).
    assert runs.texts[-1] == "ok, plan the whole trip"
    assert runs.carried[-1].startswith("**You:** how far is Rome from Florence?")


async def test_a_new_conversation_is_tagged_with_its_first_words(dispatch, channel, jobs, script, service):
    script.reply("Here's a plan.")
    runs = _Runs(say="Here's a plan.", quiet_in=await service.inbox_thread("owner"))
    await ChannelChats(service, runs, channel, jobs).message("telegram", "42", "plan my week please", [], voice=False)
    assert channel.shown() == ["[plan my week] Here's a plan."]
    assert await service.channel_thread("owner", "telegram") != await service.inbox_thread("owner")


async def test_replying_to_a_message_goes_on_in_its_conversation(dispatch, channel, jobs, script, service):
    chats = ChannelChats(service, _Runs(say="Sure.", quiet_in=await service.inbox_thread("owner")), channel, jobs)
    script.reply("Here's a plan.")
    await chats.message("telegram", "42", "plan my week", [], voice=False, message="m1")
    planned = await service.channel_thread("owner", "telegram")
    reply = channel.last_sent()
    script.reply("Moved it.")
    await chats.message("telegram", "42", "move gym to friday", [], voice=False, reply_to=reply)
    assert len(dispatch.inputs) == 1  # the reply wasn't routed
    shown = [m.text for m in await service.conversation_messages(planned)]
    assert shown == ["plan my week", "Here's a plan.", "move gym to friday", "Moved it."]
    script.reply("And Saturday too.")
    await chats.message("telegram", "42", "and saturday?", [], voice=False, reply_to="m1")
    assert [m.text for m in await service.conversation_messages(planned)][-1] == "And Saturday too."


async def test_a_run_the_daemon_starts_in_a_channels_conversation_shows_in_the_users_own_chat(
    dispatch, channel, jobs, script, service
):
    chats = ChannelChats(
        service, _Runs(say="Here's a plan.", quiet_in=await service.inbox_thread("owner")), channel, jobs
    )
    script.reply("Here's a plan.")
    await chats.message("telegram", "42", "plan my week", [], voice=False)
    planned = await service.channel_thread("owner", "telegram")
    await service.channel_wants_new("owner", "telegram")

    async def follow_up():
        yield TextDelta("The calendar sync failed; I'll retry.")
        yield Done()

    await chats.mirror("telegram", planned, follow_up())
    _, sent = channel.ops[-1]
    assert sent["chat"] == "" and "The calendar sync failed" in channel.shown()[-1]  # the user's own chat
    assert channel.shown()[-1].startswith(f"[{await service.chat_tag('owner', planned)}] ")  # tagged as any turn
    script.reply("Retried.")
    await chats.message("telegram", "42", "did it work?", [], voice=False, reply_to=channel.last_sent())
    assert [m.text for m in await service.conversation_messages(planned)][-2:] == ["did it work?", "Retried."]


async def test_a_run_the_daemon_starts_shows_in_its_channels_chat_only_while_that_channel_is_connected(
    channel, jobs, service
):
    from lo9i.core.outbox import Outbox
    from lo9i.daemon.channel_runs import ChannelMirrors, ChannelRuns
    from lo9i.daemon.runs import RunHub

    async def run(text):
        yield TextDelta(text)
        yield Done()

    class _Connected:
        async def send(self, text: str) -> list[str]:
            return []

    hub, outbox = RunHub(service.bus), Outbox()
    outbox.register("telegram", _Connected())
    mirrors = ChannelMirrors(hub, ChannelChats(service, ChannelRuns(hub), channel, jobs), outbox)
    thread_id = await service.new_thread("owner")
    mirrors.mirror(hub.start(thread_id, run("From the web app's channel."), "web"))
    mirrors.mirror(hub.start(thread_id, run("Retrying the sync."), "telegram"))
    async with asyncio.timeout(5):
        while not channel.shown() or "Retrying" not in channel.shown()[-1]:
            await asyncio.sleep(0.01)
    assert len(channel.shown()) == 1


async def test_what_a_turn_sends_replies_to_the_message_it_answers(service, channel, jobs, script):
    chats = ChannelChats(service, _Runs(say="Hello."), channel, jobs)
    script.reply("Hello.")
    await chats.message("slack", "D1", "hi", [], voice=False, message="5.0")
    sends = [data for kind, data in channel.ops if kind == "send"]
    assert sends and all(data["reply_to"] == "5.0" for data in sends)
    channel.ops.clear()
    await chats.press("slack", "D1", "6.0", "Approve bash?", "a:gone")
    assert [data["reply_to"] for kind, data in channel.ops if kind == "send"] == ["6.0", "6.0"]
    channel.ops.clear()
    script.reply("Hello.")
    await chats.message("slack", "D1", "a channel that sends no ids", [], voice=False)
    assert channel.sent() and all("reply_to" not in data for _, data in channel.ops)


async def test_a_replys_choice_pressed_goes_as_the_users_message(service, channel, jobs, script):
    asking = "Should I push?\n\n<!-- choices: Push | Cancel -->"
    script.reply(asking)
    chats = ChannelChats(service, _Runs(say=asking), channel, jobs)
    await chats.message("telegram", "42", "commit it", [], voice=False, message="m1")
    [(reply, buttons)] = [
        (data.get("message", str(i)), data["buttons"])
        for i, (kind, data) in enumerate(channel.ops, 1)
        if kind in ("send", "edit") and data["buttons"]
    ]
    assert [label for label, _ in buttons] == ["Push", "Cancel"]
    script.reply("Pushed.")
    await chats.press("telegram", "42", reply, "[inbox] Should I push?", buttons[0][1])
    edit = {"message": reply, "text": "[inbox] Should I push?", "markdown": True, "buttons": [], "keep_text": True}
    assert ("edit", {"chat": "42", **edit}) in channel.ops
    assert "Picked: Push." in channel.sent()
    inbox = await service.inbox_thread("owner")
    assert [m.text for m in await service.conversation_messages(inbox)][-2:] == ["Push", "Pushed."]
    # Something came after that reply: its buttons answer nothing.
    await chats.press("telegram", "42", reply, "[inbox] Should I push?", buttons[1][1])
    assert channel.sent()[-1] == "Something came after that reply, so its answers are gone. Write yours."
    assert [m.text for m in await service.conversation_messages(inbox)][-1] == "Pushed."


async def test_new_sends_the_next_message_to_a_new_conversation(dispatch, chats, channel, script, service):
    assert await chats.command("telegram", "clear") == "Your next message starts a new conversation."
    script.reply("Hi.")
    await chats.message("telegram", "42", "a fresh start", [], voice=False)
    assert dispatch.inputs == []
    fresh = await service.channel_thread("owner", "telegram")
    assert [m.text for m in await service.conversation_messages(fresh)] == ["a fresh start", "Hi."]
    script.reply("Routed.")
    await chats.message("telegram", "42", "something else", [], voice=False)
    assert len(dispatch.inputs) == 1
    assert await chats.command("telegram", "start") == GREETING
    assert await chats.command("telegram", "archive") == "Unknown command /archive."
    await service.set_language("es")
    assert await chats.command("telegram", "clear") == "Tu próximo mensaje empieza una conversación nueva."


async def test_a_coding_task_moves_to_a_new_conversation_handed_to_its_agent(
    chats, runs, channel, script, service, tmp_path
):
    await service.add_mcp_server(agent_plugin(trusted=True))
    script.call("start_task", agent="claude-code", repository=str(tmp_path), task="finish").reply("Moved.")
    await chats.message("telegram", "42", "fix the tests with claude", [], voice=False)
    moved = await service.channel_thread("owner", "telegram")
    handoff = await service.conversation_agent("owner", moved)
    assert handoff is not None and handoff.folder == str(tmp_path)
    assert runs.texts[-1] == "finish"


async def test_a_job_request_is_answered_from_its_buttons(chats, channel, jobs):
    await chats.press("slack", "D1", "7", "The job is waiting", "ja:i1")
    assert channel.sent() == ["This request isn't waiting any more: it already went on without it."]
    jobs._waiting["i2"] = asyncio.get_running_loop().create_future()
    await chats.press("slack", "D1", "7", "The job is waiting", "jr:i2")
    assert jobs._waiting["i2"].result() == {"approved": False, "reason": "rejected in Slack"}
    assert channel.sent()[-1] == "Rejected. It goes on without it."


async def test_a_reply_is_spoken_only_where_voice_notes_can_be_sent(service, script, jobs, monkeypatch):
    async def speaks(after_voice_message):
        return True

    async def speak(text, audio_format="wav", voice=""):
        return b"OggS" + text.encode()

    monkeypatch.setattr(service, "speaks_reply", speaks)
    monkeypatch.setattr(service, "speak", speak)
    telegram, slack = _Channel(ChatLimits(edit_seconds=0, voice=True)), _Channel()
    for channel in (telegram, slack):
        script.reply("Done.")
        await ChannelChats(service, _Runs(say="Done."), channel, jobs).message("x", "1", "go", [], voice=True)
    assert ("voice", {"chat": "1", "audio": "T2dnU0RvbmUu"}) in telegram.ops
    assert all(kind != "voice" for kind, _ in slack.ops)


async def test_a_channel_that_went_away_stops_the_turn_and_the_run_goes_on(chats, channel, script, service):
    script.reply("Still here.")
    channel.refuse = True
    chats.spawn(chats.message("telegram", "42", "hi", [], voice=False))
    for _ in range(100):
        if not chats._tasks:
            break
        await asyncio.sleep(0.01)
    inbox = await service.inbox_thread("owner")
    assert [m.text for m in await service.conversation_messages(inbox)] == ["hi", "Still here."]


async def test_pin_and_unpin_change_the_skills_of_the_channels_conversation(chats, service, script, coding):
    inbox_answer = await chats.command("telegram", "pin", "coding")
    assert inbox_answer.startswith("Skills are pinned to a conversation") and not await service.pinned_skills(
        "owner", await service.inbox_thread("owner")
    )
    side = await service.new_thread("owner")
    await service.chat_messages_in("owner", "telegram", "42", ["7"], side)
    script.reply("Sure.")
    await chats.message("telegram", "42", "fix the parser", [], voice=False, reply_to="7")
    tag = await service.chat_tag("owner", side)
    assert await chats.command("telegram", "pin", "") == f"No skills pinned in [{tag}]: /pin <skill>."
    pinned = await chats.command("telegram", "pin", " coding ")
    assert pinned == f"Pinned coding to [{tag}], from your next message there."
    assert await service.pinned_skills("owner", side) == ["coding"]
    assert await chats.command("telegram", "pin", "") == f"Pinned in [{tag}]: coding."
    assert "missing" in await chats.command("telegram", "pin", "missing")
    assert await chats.command("telegram", "unpin", "") == "Which skill? /unpin <skill>."
    unpinned = await chats.command("telegram", "unpin", "coding")
    assert unpinned == f"Unpinned coding from [{tag}], from your next message there."
    assert await service.pinned_skills("owner", side) == []


async def test_a_pin_sent_as_a_reply_goes_to_that_messages_conversation(chats, service, script, coding):
    side = await service.new_thread("owner")
    await service.chat_messages_in("owner", "telegram", "42", ["7"], side)
    script.reply("Noted.")
    await chats.message("telegram", "42", "what's new?", [], voice=False)  # answered in the inbox
    pinned = await chats.command("telegram", "pin", "coding", chat="42", reply_to="7")
    assert pinned.startswith("Pinned coding to [") and await service.pinned_skills("owner", side) == ["coding"]
    # A message it doesn't know of (or no reply, as a Slack slash command) falls back to the last conversation.
    assert (await chats.command("telegram", "pin", "coding", chat="42", reply_to="99")).startswith(
        "Skills are pinned to a conversation"
    )
    await chats.command("telegram", "unpin", "coding", chat="42", reply_to="7")
    assert await service.pinned_skills("owner", side) == []


async def test_a_pin_after_clear_is_the_new_conversations(chats, service, script, coding):
    side = await service.new_thread("owner")
    await service.chat_messages_in("owner", "telegram", "42", ["7"], side)
    script.reply("Sure.")
    await chats.message("telegram", "42", "fix the parser", [], voice=False, reply_to="7")
    await chats.command("telegram", "clear")
    pinned = await chats.command("telegram", "pin", "coding")
    assert pinned == "Pinned coding to [the new conversation], from your next message there."
    assert await service.pinned_skills("owner", side) == []  # not the one before /clear
    script.reply("Hi.")
    await chats.message("telegram", "42", "a fresh start", [], voice=False)
    fresh = await service.channel_thread("owner", "telegram")
    assert fresh != side and await service.pinned_skills("owner", fresh) == ["coding"]
    assert [m.text for m in await service.conversation_messages(fresh)] == ["a fresh start", "Hi."]


async def test_an_agents_command_hands_the_channels_conversation_to_it_and_back(chats, service, script, tmp_path):
    assert [c["command"] for c in await service.channel_commands()] == ["clear", "anon", "pin", "unpin"]
    await service.add_mcp_server(agent_plugin())
    assert (await service.channel_commands())[-1]["command"] == "claude"
    asked = await chats.command("telegram", "claude", "")
    assert asked.startswith("Give Claude Code a folder to work in") and "/claude " in asked
    handed = await chats.command("telegram", "claude", f" {tmp_path} ")
    assert handed.startswith(f"Claude Code answers from your next message, working in {tmp_path}.")
    thread = await service.channel_thread("owner", "telegram")
    assert thread != await service.inbox_thread("owner")  # the inbox isn't handed: a new conversation is
    assert (await service.conversation_agent("owner", thread)).folder == str(tmp_path)
    assert "isn't an existing folder" in await chats.command("telegram", "claude", str(tmp_path / "missing"))
    assert await chats.command("telegram", "claude", "off") == "The assistant answers again from your next message."
    assert await service.conversation_agent("owner", thread) is None


async def test_an_agents_command_after_clear_hands_the_new_conversation(chats, service, script, tmp_path):
    await service.add_mcp_server(agent_plugin())
    side = await service.new_thread("owner")
    await service.chat_messages_in("owner", "telegram", "42", ["7"], side)
    script.reply("Sure.")
    await chats.message("telegram", "42", "fix the parser", [], voice=False, reply_to="7")
    await chats.command("telegram", "clear")
    await chats.command("telegram", "claude", str(tmp_path))
    fresh = await service.channel_thread("owner", "telegram")
    assert fresh != side and await service.conversation_agent("owner", side) is None
    assert (await service.conversation_agent("owner", fresh)).folder == str(tmp_path)
    # The next message goes to the one handed over, not to yet another new one.
    assert await service.channel_takes_new("owner", "telegram") is None


async def test_an_agents_command_sent_as_a_reply_hands_that_messages_conversation(chats, service, script, tmp_path):
    await service.add_mcp_server(agent_plugin())
    side = await service.new_thread("owner")
    await service.chat_messages_in("owner", "telegram", "42", ["7"], side)
    script.reply("Noted.")
    await chats.message("telegram", "42", "what's new?", [], voice=False)  # answered in the inbox
    await chats.command("telegram", "clear")
    await chats.command("telegram", "claude", str(tmp_path), chat="42", reply_to="7")
    assert (await service.conversation_agent("owner", side)).folder == str(tmp_path)
    # Its messages go on there: the /clear before it is dropped.
    assert await service.channel_thread("owner", "telegram") == side
    assert await service.channel_takes_new("owner", "telegram") is None
    await chats.command("telegram", "claude", "off", chat="42", reply_to="7")
    assert await service.conversation_agent("owner", side) is None


async def test_a_message_sent_while_an_update_installs_is_kept_and_answered_in_its_chat_later(
    service, channel, jobs, script
):
    side = await service.new_thread("owner")
    # The user replies to a message of the side conversation's.
    await service.chat_messages_in("owner", "telegram", "42", ["7"], side)
    chats = ChannelChats(service, _Runs(), channel, jobs)
    await service.hold_runs()
    await chats.message("telegram", "42", "still there?", [], voice=False, reply_to="7", message="8")
    assert channel.sent() == ["⏳ An update is being installed. I'll answer this once it's done."]
    [kept] = await service.held_runs("owner")
    assert (kept.thread_id, kept.origin.data) == (side, {"chat": "42", "message": "8", "voice": False})

    service.release_runs()
    script.reply("Back, and yes.")
    runs = _Runs(say="Back, and yes.")
    await ChannelChats(service, runs, channel, jobs).replay(kept)
    assert channel.shown()[-1] == "[still there?] Back, and yes."
    assert (runs.texts[-1], runs.held[-1]) == ("still there?", kept.id)
    assert await service.chat_message_thread("owner", "telegram", "42", "8") == side


async def test_a_clear_from_before_new_conversations_were_named_still_starts_one(chats, service, script):
    await service.store.aput(("channel_new", "owner"), "telegram", {"new": True})
    script.reply("Hi.")
    await chats.message("telegram", "42", "a fresh start", [], voice=False)
    fresh = await service.channel_thread("owner", "telegram")
    assert fresh != await service.inbox_thread("owner")
    assert [m.text for m in await service.conversation_messages(fresh)] == ["a fresh start", "Hi."]
    assert await service.channel_new_thread("owner", "telegram") is None


async def test_a_new_conversation_that_used_a_skill_with_a_home_goes_on_there(dispatch, channel, jobs, script, service):
    home = await skill_homes.make_home(service.store, "owner", "watchlist")
    script.call("use_skill", name="watchlist").reply("Added.")
    runs = _Runs(quiet_in=await service.inbox_thread("owner"))
    chats = ChannelChats(service, runs, channel, jobs)
    await chats.message("telegram", "42", "Gachiakuta", [], voice=False, message="m1")
    assert await service.channel_thread("owner", "telegram") == home.thread_id
    assert [c.thread_id for c in await conversations.recent(service.store, "owner") if c.title == "Gachiakuta"] == []
    # Replying to the user's message or to the reply goes on in the home.
    assert await service.chat_message_thread("owner", "telegram", "42", "m1") == home.thread_id
    assert await service.chat_message_thread("owner", "telegram", "42", channel.last_sent()) == home.thread_id


async def test_a_message_sent_again_is_run_once(service, channel, jobs, script):
    """A channel sends a message again when its connection dropped before it could tell the daemon took it."""
    script.reply("Hello from lo9i")
    chats = ChannelChats(service, _Runs(say="Hello"), channel, jobs)
    await asyncio.gather(
        chats.message("telegram", "42", "hi", [], voice=False, message="m1"),
        chats.message("telegram", "42", "hi", [], voice=False, message="m1"),
    )
    # After a restart of the daemon too: the conversation keeps the message.
    await ChannelChats(service, _Runs(say="Hello"), channel, jobs).message("telegram", "42", "hi", [], False, "", "m1")
    inbox = await service.inbox_thread("owner")
    assert [m.text for m in await service.conversation_messages(inbox)] == ["hi", "Hello from lo9i"]
    assert len(channel.sent()) == 1


async def test_anon_sends_the_next_messages_to_an_anonymous_conversation_until_clear(chats, service, script):
    await chats.command("telegram", "anon")
    script.reply("One.").reply("Two.")
    await chats.message("telegram", "42", "first", [], voice=False)
    await chats.message("telegram", "42", "second", [], voice=False)
    [anonymous] = await conversations.anonymous(service.store, "owner")
    shown = [m.text for m in await service.conversation_messages(anonymous.thread_id)]
    assert shown == ["first", "One.", "second", "Two."]
    await chats.command("telegram", "clear")
    assert await conversations.anonymous(service.store, "owner") == []
    await chats.message("telegram", "42", "third", [], voice=False)
    assert await conversations.anonymous(service.store, "owner") == []


async def test_an_anonymous_conversation_left_idle_is_said_to_have_ended(chats, service):
    await chats.command("telegram", "anon")
    await chats.message("telegram", "42", "first", [], voice=False)
    told: list[str] = []

    class Sender:
        async def send(self, text: str) -> list[str]:
            told.append(text)
            return []

    service.outbox.register("telegram", Sender())
    [anonymous] = await conversations.anonymous(service.store, "owner")
    await service.end_anonymous("owner", anonymous.thread_id)
    assert len(told) == 1 and "/anon" in told[0]
    assert not await service.channel_anonymous("owner", "telegram")
