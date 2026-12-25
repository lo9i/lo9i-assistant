"""Full-screen terminal app: the navigation on the left (sidebar.py), the chat beside it, and each page in the chat's
place when it's picked there or by its slash command (page.py)."""

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from functools import partial
from typing import Any, ClassVar

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widget import Widget
from textual.widgets import Header, Input

from lo9i.client import DaemonClient, DaemonUnavailableError, clipboard
from lo9i.client.daemon_client import offered_plugin
from lo9i.client.daemon_client.conversations import OpenedConversation
from lo9i.client.files import load_attachment
from lo9i.client.live import LiveConversation
from lo9i.client.recorder import Recorder, RecordingUnavailableError
from lo9i.client.recorder import available as recording_available
from lo9i.core.agent import (
    Agent,
    Alert,
    ConversationError,
    FoundServer,
    HandoffError,
    InvalidNameError,
    LanguageError,
    ModelChangeError,
    Session,
    SkillError,
)
from lo9i.core.anonymous import is_anonymous
from lo9i.core.attachments import Attachment
from lo9i.core.config import settings
from lo9i.core.events import (
    Dispatched,
    Event,
    is_form,
    is_plugin_offer,
    is_plugin_setup,
    is_question,
)
from lo9i.protocol import event_from_dict
from lo9i_terminal import i18n
from lo9i_terminal.commands import GET_TO_KNOW_ME, Command, agent_commands, help_lines
from lo9i_terminal.history import History
from lo9i_terminal.i18n import t, translatable
from lo9i_terminal.jobs_text import status as job_status
from lo9i_terminal.models_text import model_lines
from lo9i_terminal.nav import CHAT, OPEN, SETTINGS, SETTINGS_SECTIONS, NavState
from lo9i_terminal.preferences import Preferences
from lo9i_terminal.subagents_text import running_line
from lo9i_terminal.tasks_text import task_line
from lo9i_terminal.tui.attachments import AttachmentBar
from lo9i_terminal.tui.command_menu import CommandMenu
from lo9i_terminal.tui.copying import CopiesItself
from lo9i_terminal.tui.daemon_errors import reports_daemon_unavailable
from lo9i_terminal.tui.followed import FollowedRuns
from lo9i_terminal.tui.footer import ShownFooter
from lo9i_terminal.tui.history import Loaders, show_history
from lo9i_terminal.tui.live import handlers as live_handlers
from lo9i_terminal.tui.mouse import switch_mouse
from lo9i_terminal.tui.nav_reading import read_nav
from lo9i_terminal.tui.page import PageScreen
from lo9i_terminal.tui.plugin_updates import PluginUpdates
from lo9i_terminal.tui.prompt import PromptInput
from lo9i_terminal.tui.screens import (
    AboutYouScreen,
    AgentFolderScreen,
    AlertsScreen,
    ApprovalScreen,
    BackupModelsSection,
    BriefingSection,
    ChannelSetupScreen,
    ContextPartsSection,
    ConversationsScreen,
    DevicesScreen,
    DoctorSection,
    EmailRecipientsSection,
    EmailScreen,
    FilesScreen,
    FolderScreen,
    FormScreen,
    HomeScreen,
    HostSection,
    JobsScreen,
    KeptKeysListSection,
    LanguageSection,
    LogsSection,
    McpSection,
    ModelSection,
    NotificationsScreen,
    OpenConversationsScreen,
    PluginSettingsScreen,
    PluginSignInScreen,
    PluginsSection,
    ProfileSection,
    PromptsSection,
    QuestionScreen,
    RepositoryInstallScreen,
    SandboxSection,
    SessionsSection,
    SettingsScreen,
    SkillImportsSection,
    SkillsSection,
    SpeechToTextSection,
    SpendingLimitsSection,
    SpokenRepliesSection,
    StartupSection,
    SubagentsScreen,
    SuggestedPluginsScreen,
    UsageScreen,
    WebSearchSection,
)
from lo9i_terminal.tui.screens.home_section import HomePlugins
from lo9i_terminal.tui.screens.host import ending_text
from lo9i_terminal.tui.section import SettingsSection
from lo9i_terminal.tui.sidebar import Sidebar
from lo9i_terminal.tui.theme import NAME as THEME_NAME
from lo9i_terminal.tui.theme import THEME
from lo9i_terminal.tui.turn import TurnView
from lo9i_terminal.tui.widgets import (
    RESENT,
    BriefNote,
    CarriedNote,
    ChoicesNote,
    ConnectionNote,
    ContextFuel,
    FollowUpNote,
    HeldNote,
    ModelChangedNote,
    MouseStatus,
    StatusLine,
    SystemNote,
    UserMessage,
)

_MIN_RECORDING_SECONDS = 0.5
# The title when the user hasn't named the assistant.
_DEFAULT_TITLE = "lo9i assistant"
# Events that change what the sidebar counts or lists.
_NAV_EVENTS = frozenset(
    {
        "notifications",
        "plugins",
        "subagents",
        "run",
        "run_finished",
        "agent_task_reports",
        # Alerts: failures are kept with the servers and skills, the health check's with its reports, and the
        # briefing's and reviews' with them.
        "mcp",
        "skills",
        "doctor",
        "proactive",
    }
)


class AssistantApp(App):
    CSS_PATH = "app.tcss"
    # The / command menu covers what the palette would; its footer spot shows the mouse state.
    ENABLE_COMMAND_PALETTE = False
    TITLE = _DEFAULT_TITLE
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+n", "new_thread", translatable("New conversation")),
        Binding("ctrl+o", "open_conversations", translatable("Open conversations")),
        Binding("f3", "toggle_recording", translatable("Record voice")),
        Binding("f4", "toggle_sidebar", translatable("Sidebar")),
        Binding("f5", "focus_sidebar", translatable("Navigate")),
        # Priority, so it runs before the message box's own Ctrl+V, which pastes only text copied
        # inside the app.
        Binding("ctrl+v", "paste", translatable("Paste"), show=False, priority=True),
        # Priority, as Textual's own: a dialog's bindings end the chain before the app's.
        Binding("ctrl+q", "quit", translatable("Quit"), priority=True),
        Binding("ctrl+c", "copy_or_quit", show=False, priority=True),
        Binding("escape", "stop", translatable("Stop"), show=False),
        # Priority, so it runs before the message box's own Backspace; only when the box is empty.
        Binding("backspace", "remove_attachment", show=False, priority=True),
        Binding("tab", "complete_command", show=False, priority=True),
        Binding("up", "arrow(-1)", show=False, priority=True),
        Binding("down", "arrow(1)", show=False, priority=True),
    ]

    def __init__(self, service: DaemonClient, session: Session, history: History, preferences: Preferences) -> None:
        super().__init__()
        # The app's own colors (theme.py), not the terminal's palette, so it looks the same in every terminal.
        self.ansi_color = False
        self._service = service
        self._live = LiveConversation(service, session, service.clients.own_id)
        # The app starts on the inbox (main.py); a message there goes where it belongs.
        self._inbox_id = session.thread_id
        # The conversations shown here, in the order they were first shown, to switch between (Ctrl+O); never the inbox.
        self._opened: list[str] = []
        self._history = history
        self._preferences = preferences
        # The turn this app runs in the conversation shown (_turn_here), while one runs.
        self._turn_token: object | None = None
        # The approval or question dialog open for this conversation's run, while one is (_ask).
        self._asking: Screen[Any] | None = None
        # Whether the event stream opened once: the first time, the inbox's runs in progress are read (_listen).
        self._listened = False
        # The runs shown that this app isn't streaming itself (another app's, a channel's, the daemon's).
        self._followed_runs = FollowedRuns()
        self._recorder = Recorder()
        # F3 is hidden when this session has no microphone (see client/recorder.py).
        self._can_record = recording_available()
        self._can_paste = clipboard.available()
        # The commands installed plugins' agents add, like /claude (refresh_agents).
        self._agent_commands: list[Command] = []
        self._agents: dict[str, Agent] = {}
        # What the sidebar lists and counts (refresh_nav), and the focus F5 took it from.
        self._nav_state = NavState()
        # While the event stream is lost (ConnectionNote): calls that fail then don't each say so.
        self.daemon_lost = False
        self._before_sidebar: Widget | None = None
        self._plugin_updates = PluginUpdates(service.repositories, lambda text: self.notify(text, timeout=10))
        self._commands: dict[str, Callable[[str], Awaitable[None]]] = {
            "/clear": self._command_clear,
            "/anon": self._command_anon,
            "/close": self._command_close,
            "/inbox": self._command_inbox,
            "/move": self._command_move,
            "/conversations": self._command_conversations,
            "/open": self._command_open,
            "/notifications": self._command_notifications,
            "/alerts": self._command_alerts,
            "/subagents": self._command_subagents,
            "/attach": self._command_attach,
            "/jobs": self._command_jobs,
            "/devices": self._command_devices,
            "/files": self._command_files,
            "/folder": self._command_folder,
            "/usage": self._command_usage,
            "/home": self._command_home,
            "/name": self._command_name,
            **{f"/{key}": self._settings_command(key) for key in SETTINGS_SECTIONS},
            "/language": self._command_language,
            "/pin": self._command_pin,
            "/unpin": self._command_unpin,
            "/use": self._command_use,
            "/get-to-know-me": self._command_get_to_know_me,
            "/about-you": self._command_about_you,
            "/mouse": self._command_mouse,
            "/help": self._command_help,
            "/quit": self._command_quit,
        }

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="body"):
            yield Sidebar(CHAT, self._nav_state, self.sidebar_collapsed)
            with Vertical(id="chat-column"):
                with Horizontal(id="main"):
                    yield VerticalScroll(id="chat")
                yield ConnectionNote()
                yield StatusLine(id="status")
                yield CommandMenu(id="command-menu")
                # One bordered box: the attached files, then the text being typed.
                with Horizontal(id="prompt-box"):
                    yield AttachmentBar(id="attachments")
                    yield PromptInput(placeholder=self._placeholder(), id="prompt")
        with Horizontal(id="footer-row"):
            yield ShownFooter()
            yield ContextFuel()
            yield MouseStatus(self._preferences.mouse)

    @reports_daemon_unavailable
    async def on_mount(self) -> None:
        self.register_theme(THEME)
        self.theme = THEME_NAME
        await self.refresh_thread()
        self.query_one("#chat", VerticalScroll).anchor()
        self.query_one("#prompt", Input).focus()
        self._listen()
        await self.refresh_title()
        await self.refresh_plugin_updates()
        await self.refresh_agents()
        self._answer_pending()
        if (await self._service.memory.about_you()).needed:
            self._about_you()

    @work(exclusive=True, group="events")
    async def _listen(self) -> None:
        """Daemon events for as long as the app runs (see live.py)."""
        dispatch = live_handlers(self)
        note = self.query_one(ConnectionNote)
        async for kind, data in self._service.events(on_open=self._stream_opened, on_lost=note.lost):
            handler = dispatch.get(kind)
            result = handler(data) if handler else None
            if result is not None:
                await result

    def _stream_opened(self) -> None:
        """The first time, the inbox's runs in progress are read only now: the stream announces every run
        started after it opened, so none falls between the two. Runs it announces wait for that read."""
        self.query_one(ConnectionNote).back()
        if self._listened:
            return
        self._listened = True
        if self._live.session.thread_id != self._inbox_id:
            return  # Moved on before it opened: that conversation's opening read its runs.
        self._followed_runs.loading()
        self._read_in_progress()

    @work(group="mirror")
    @reports_daemon_unavailable
    async def _read_in_progress(self) -> None:
        """Cancelled when another conversation opens, which then says when its own runs have loaded."""
        try:
            opened = await self._service.conversations.live(self._live.session.thread_id)
        except DaemonUnavailableError:
            self._followed_runs.loaded()
            raise
        self._followed_runs.loaded()
        self._follow(opened.runs)

    async def reload_host(self) -> None:
        """The runs a restart or stop waits for changed: /host says how many are left."""
        for host in self.screen.query(HostSection):
            await host.reload()

    def reload_screen(self, kind: str) -> None:
        """The open screen reads what the event `kind` changed again, if it shows that: each screen that reloads
        names the events it shows in `RELOADS_ON`. In the background, so the events after it (a reply shown live,
        an approval) don't wait for it; a newer reload replaces one running."""
        if kind in _NAV_EVENTS:
            self.refresh_nav()
        screen = self.screen
        for shown in (screen, *(screen.sections if isinstance(screen, SettingsScreen) else ())):
            reload = getattr(shown, "reload", None)
            if reload is not None and kind in getattr(shown, "RELOADS_ON", ()):
                shown.run_worker(reload, group="reload", exclusive=True)

    def _stop_showing_turn(self) -> None:
        """Leaving the conversation: stop showing everything tied to it, the reply in progress, an approval
        being answered and the runs followed. The daemon finishes them and tells us when they're done."""
        self._stop_turn()
        self.workers.cancel_group(self, "mirror")

    def _stop_turn(self) -> None:
        """The turn ends here at once: the next one isn't refused while the cancelled worker winds down, and its
        dialog goes with it (cancelling doesn't close a screen it waits on)."""
        self.workers.cancel_group(self, "turn")
        self.workers.cancel_group(self, "pending")
        self._turn_token = None
        if self._asking is not None and self.screen is self._asking:
            self._asking.dismiss()

    @property
    def _busy(self) -> bool:
        return self._turn_token is not None

    @contextmanager
    def _turn_here(self) -> Iterator[None]:
        """A turn runs until it ends or `_stop_turn`, whichever comes first."""
        token = self._turn_token = object()
        try:
            yield
        finally:
            if self._turn_token is token:
                self._turn_token = None

    def run_finished(self, run: dict[str, Any]) -> None:
        if run["thread_id"] == self._live.session.thread_id:
            # It may have stopped for an approval no one answered yet.
            self._answer_pending()
        if not self._live.left_run_finished(run):
            return
        excerpt = run["reply"][:160] + ("…" if len(run["reply"]) > 160 else "")
        severity = "information" if run["status"] == "ok" else "warning"
        self.notify(
            t("Previous conversation finished: {reply}", reply=excerpt or run["status"]), severity=severity, timeout=10
        )

    def show_job(self, job: dict[str, Any]) -> None:
        severity = "information" if job["status"] == "ok" else "warning"
        self.notify(t("Job {name}: {status}", name=job["name"], status=job_status(job["status"])), severity=severity)

    def show_background_ended(self, ended: dict[str, Any]) -> None:
        """A toast can't be opened: /notifications opens the conversation it ended in."""
        text = t("{text} (/notifications opens it)", text=ended["text"])
        self.notify(text, severity="information" if ended["ok"] else "warning", timeout=10)

    async def show_subagent(self, subagent: dict[str, Any]) -> None:
        """A background subagent changed: the line under the title, and a notice when it waits for the user. Its end
        comes as background work's (show_background_ended)."""
        await self.refresh_thread()
        if subagent["status"] != "waiting":
            return
        here = subagent["thread_id"] == self._live.session.thread_id
        text = (
            t("A subagent is waiting for your answer: /subagents")
            if here
            else t("A subagent in another conversation is waiting for your answer.")
        )
        self.notify(text, severity="warning", timeout=10)

    def show_failing(self, failing: dict[str, Any]) -> None:
        values = {"name": failing["name"], "error": failing["error"]}
        if failing["area"] == "mcp":
            self.notify(t("The MCP server {name} keeps failing: {error}. See /mcp.", **values), severity="warning")
        else:
            self.notify(t("The skill {name} keeps failing: {error}. See /skills.", **values), severity="warning")

    def show_ending(self, ending: dict[str, Any]) -> None:
        """Any app asked for a restart or stop, or took one back, or an update was installed (daemon/shutdown.py)."""
        restart = ending["ending"] == "restart"
        if ending.get("taken_back"):
            self.notify(
                t("The restart was cancelled: the assistant keeps running.")
                if restart
                else t("The stop was cancelled: the assistant keeps running.")
            )
            return
        said = ending_text("restarts" if restart else "stops", ending["waiting_for_runs"], ending["waiting_for_update"])
        back = t("This app reconnects when it's back.") if restart else t("Start it again on the computer it runs on.")
        self.notify(f"{said} {back}", timeout=15)

    def show_signed_out(self, signed_out: dict[str, Any]) -> None:
        self.notify(
            t("The MCP server {name} needs you to sign in again. See /mcp.", name=signed_out["name"]),
            severity="warning",
        )

    async def show_sign_in_refused(self, refused: dict[str, Any]) -> None:
        """In the plugin's sign-in screen when it's open, which waits for the browser; a notification otherwise."""
        screen = self.screen
        if isinstance(screen, PluginSignInScreen) and await screen.refused(refused["name"], refused["error"]):
            return
        self.notify(refused["error"], severity="warning", timeout=15)

    def mirror_run(self, run: dict[str, Any]) -> None:
        """Show a run started elsewhere in this conversation (another client or channel) as it happens."""
        if self._live.started_elsewhere(run):
            self._drop_answered_elsewhere()
            self._follow([run])

    @reports_daemon_unavailable
    async def go_where_sent(self, sent: dict[str, Any]) -> None:
        """A message this app wrote in the inbox while an update installed, which the daemon sent on after it
        (daemon/held.py): while this app is still on the inbox, it goes where the message went, as after sending one
        on itself, and shows its run there."""
        dispatched = event_from_dict(sent["dispatched"])
        if not self._live.sent_here(sent) or self._busy or not isinstance(dispatched, Dispatched):
            return
        await self._open(dispatched.thread_id)
        self.notify(t("→ {title}. /inbox goes back.", title=dispatched.title))

    def _drop_answered_elsewhere(self) -> None:
        """A run started elsewhere while this conversation's approval is asked here: another app answered it (or
        a new message went past it), so the dialog goes and its answer isn't sent; the run shows instead."""
        if self._asking is not None:
            self._stop_turn()

    @work(group="mirror")
    @reports_daemon_unavailable
    async def _follow(self, runs: list[dict[str, Any]]) -> None:
        """Shows the runs not shown yet from their start, one after another as they run, while this conversation
        is the one shown."""
        for run in await self._followed_runs.unseen(runs):
            if run["thread_id"] != self._live.session.thread_id:
                return
            await self._show_started(run)
            await TurnView(self._chat, self._status).render(self._service.follow_run(run["run_id"]))

    async def _show_started(self, run: dict[str, Any]) -> None:
        """What the run answers: what the user wrote, from where when it wasn't this app, a coding task the
        assistant wrote for its agent, or a follow-up's notice, after the quick exchange the inbox carried with a
        message it sent on. What this app showed already when it was kept while an update installed moves to the end
        instead."""
        if held := next((n for n in self._chat.query(HeldNote) if run.get("held") and n.held_id == run["held"]), None):
            await self._start_held(held)
            return
        if run.get("carried"):
            await self._chat.mount(CarriedNote(run["carried"]))
        if run["text"] and run.get("brief"):
            await self._chat.mount(BriefNote(run["text"], run["brief"]))
        elif run["text"]:
            text = run["text"] if self._live.own(run) else f"[{run['channel']}] {run['text']}"
            await self._chat.mount(UserMessage(text, [], RESENT if run.get("resent") else ""))
        if run.get("notice"):
            await self._chat.mount(FollowUpNote(run["notice"]))

    async def _start_held(self, note: HeldNote) -> None:
        """What the user sent while an update installed, moved to the end as its run starts, without its note: it
        shows after the replies of the runs kept before it, whichever order they were shown in."""
        shown = list(self._chat.children)
        at = shown.index(note)
        start = max((i for i, widget in enumerate(shown[:at]) if isinstance(widget, UserMessage)), default=at)
        for widget in shown[start:at]:
            self._chat.move_child(widget, after=self._chat.children[-1])
        await note.remove()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """F3 only when recording can work; Esc only while a reply runs; Up, Down and Ctrl+V only
        in the message box (command menu, history, pasting); Backspace only in an empty message box
        with files attached. Otherwise keys reach the focused widget as usual."""
        if action == "toggle_recording":
            return self._can_record
        if action in ("toggle_sidebar", "focus_sidebar"):
            # Not while a dialog is over the page: its sidebar can't be used then.
            return bool(self.screen.query(Sidebar))
        if action == "stop":
            return self._busy or self._mirroring()
        if action == "remove_attachment":
            return self._prompt_focused() and not self._prompt.value and bool(self._attachment_bar.pending)
        if action == "paste":
            return self._can_paste and self._prompt_focused()
        if action == "arrow":
            return self._prompt_focused()
        return True

    def _prompt_focused(self) -> bool:
        """Whether the message box has the focus now. Not `has_focus`: the main screen keeps it
        while a dialog is open over it, and the dialog's keys would be taken."""
        return self.focused is self._prompt

    @property
    def _prompt(self) -> Input:
        return self.query_one("#prompt", Input)

    def _mirroring(self) -> bool:
        return any(w.group == "mirror" and w.is_running for w in self.workers)

    @reports_daemon_unavailable
    async def action_stop(self) -> None:
        """Stop the reply in progress, wherever it was started. The daemon ends it with Cancelled,
        which every channel showing it displays."""
        await self._service.cancel(self._live.session)

    def action_copy_or_quit(self) -> None:
        """Ctrl+C copies what's selected, in the focused field or on the screen, else what the focused widget has to
        copy (CopiesItself: the folder tree's entry), and with nothing to copy quits, on any screen (Textual's own only
        says to press Ctrl+Q, and not over a dialog)."""
        selected = getattr(self.focused, "selected_text", "") or self.screen.get_selected_text()
        if selected:
            self.copy_to_clipboard(selected)
        elif not (isinstance(self.focused, CopiesItself) and self.focused.copy_itself()):
            self.exit()

    def _menu_active(self) -> bool:
        return self.query_one(CommandMenu).open and self._prompt_focused()

    def action_arrow(self, step: int) -> None:
        """Moves the command menu's highlight while it's open; otherwise walks the history."""
        if self._menu_active():
            self.query_one(CommandMenu).move(step)
            return
        prompt = self.query_one("#prompt", Input)
        entry = self._history.previous(prompt.value) if step < 0 else self._history.next()
        if entry is not None:
            prompt.value = entry
            prompt.cursor_position = len(entry)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "prompt":
            # A command recalled from history is run with Enter as it is, without the menu.
            text = "" if self._history.is_recalled(event.value) else event.value
            self.query_one(CommandMenu).filter(text)

    def action_complete_command(self) -> None:
        """Tab completes the highlighted command while the menu is open; otherwise it moves focus."""
        if not self._menu_active():
            self.screen.focus_next()
            return
        command = self.query_one(CommandMenu).highlighted
        if command is not None:
            self._complete(command)

    def _complete(self, command: Command) -> None:
        prompt = self.query_one("#prompt", Input)
        prompt.value = command.name + (" " if command.takes_argument else "")
        prompt.cursor_position = len(prompt.value)

    @reports_daemon_unavailable
    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "prompt":
            return
        picked = self.query_one(CommandMenu).highlighted
        if picked is not None:
            # Enter picks the highlighted command: commands that need an argument are completed
            # so it can be typed, the rest run right away.
            if picked.takes_argument:
                self._complete(picked)
                return
            event.input.value = picked.name
        text = event.input.value.strip()
        event.input.clear()
        self._history.add(text)
        if (choice := self._typed_choice(text)) is not None:
            await self._send_with_attachments(choice)
            return
        name, _, arg = text.partition(" ")
        command = self._commands.get(name)
        if command:
            await command(arg.strip())
        elif name in self._agents:
            await self._command_agent(name, arg.strip())
        elif text or self._attachment_bar.pending:
            await self._send_with_attachments(text)

    def _typed_choice(self, text: str) -> str | None:
        """The choice of the last reply's that `text` names by its number, while they show."""
        offered = self._chat.query(ChoicesNote)
        return offered.last().picked(text) if offered else None

    async def action_pick_choice(self, index: int) -> None:
        """A choice of the last reply's clicked: sent as the user's message."""
        offered = self._chat.query(ChoicesNote)
        if offered and 0 <= index < len(offered.last().offered):
            await self._send_with_attachments(offered.last().offered[index])

    async def _send_with_attachments(self, text: str) -> None:
        """Attached files stay until the message is actually sent."""
        if await self._send(text, self._attachment_bar.pending):
            await self._attachment_bar.clear()

    async def _send(self, text: str, attachments: list[Attachment]) -> bool:
        """Returns False when a reply is still running, so nothing was sent."""
        if self._busy:
            self.notify(t("The assistant is still working on the last message."), severity="warning")
            return False
        await self._chat.query(ChoicesNote).remove()
        await self._chat.mount(UserMessage(text or _attachment_label(attachments), [a.name for a in attachments]))
        self._run_turn(text, attachments)
        return True

    @property
    def _attachment_bar(self) -> AttachmentBar:
        return self.query_one(AttachmentBar)

    @work(exclusive=True, group="turn")
    async def _run_turn(self, text: str, attachments: list[Attachment]) -> None:
        session = replace(self._live.session)
        with self._turn_here():
            try:
                await self._turn(session, lambda: self._service.send(session, text, attachments))
            except DaemonUnavailableError as e:
                self._status.clear()
                self.notify(f"{e} " + t("Your message may not have been answered."), severity="error", timeout=10)

    async def _turn(self, session: Session, start: Callable[[], AsyncIterator[Event]]) -> None:
        """Runs the turn from `start` in `session`'s conversation (a copy: the app's own changes when it moves to
        another), then goes where the inbox sent its message on."""
        view = TurnView(self._chat, self._status)
        approvals = await view.render(start())
        while approvals:
            decisions = {a.interrupt_id: await self._decide(a.request) for a in approvals}
            approvals = await view.render(self._service.resume(session, decisions))
        if view.dispatched is not None:
            await self._go_on(view.dispatched)

    async def _go_on(self, dispatched: Dispatched) -> None:
        """The inbox sent the message on: to the conversation it went to, or a new one, where it's sent as it
        was written. The next message goes there too; /inbox goes back."""
        if dispatched.thread_id:
            await self._open(dispatched.thread_id)
        else:
            await self._live.start_new()
            await self._chat.remove_children()
            await self.refresh_thread()
        self.notify(t("→ {title}. /inbox goes back.", title=dispatched.title))
        if dispatched.carried:
            await self._chat.mount(CarriedNote(dispatched.carried))
        if dispatched.brief:
            await self._chat.mount(BriefNote(dispatched.text, dispatched.brief))
        else:
            await self._chat.mount(UserMessage(dispatched.text, []))
        session = replace(self._live.session)
        await self._turn(
            session,
            lambda: self._service.send_dispatched(
                session, dispatched.id, dispatched.text, dispatched.brief, dispatched.carried
            ),
        )

    async def _open(self, thread_id: str) -> None:
        await self._live.resume(thread_id)
        await self.refresh_thread()
        await self._show_history(thread_id)
        self._answer_pending()

    async def _show_history(self, thread_id: str) -> None:
        """The conversation's history up to its runs in progress, then those runs from their start, as if this app
        had been watching them."""
        conversations = self._service.conversations
        opened = await self._open_live(thread_id)
        try:
            loaders = Loaders(
                partial(conversations.tool_call, thread_id), partial(conversations.tool_call_step, thread_id)
            )
            await show_history(self._chat, opened.messages, loaders)
        finally:
            self._followed_runs.loaded()
        self._follow(opened.runs)

    async def _follow_in_progress(self) -> None:
        """The runs in progress in the inbox, which shows the list of conversations instead of its history."""
        opened = await self._open_live(self._live.session.thread_id)
        self._followed_runs.loaded()
        self._follow(opened.runs)

    async def _open_live(self, thread_id: str) -> OpenedConversation:
        """Stops showing the last conversation's runs and loads this one's; runs announced meanwhile wait for
        `loaded`."""
        self.workers.cancel_group(self, "mirror")
        self._followed_runs.loading()
        try:
            return await self._service.conversations.live(thread_id)
        except BaseException:
            self._followed_runs.loaded()
            raise

    def _answer_pending(self) -> None:
        """Asks what the conversation's run stopped for and still waits on, whoever started it (another app, a
        channel, the daemon's queued runs, this app before it restarted), and goes on with the answers as this
        app's own turn, as the web app does. Not while a turn runs here: it asks for its own run's approvals,
        and one answering already is never cancelled (a `run_finished` for its run comes while it runs)."""
        if not self._busy:
            self._ask_pending(replace(self._live.session))

    @work(exclusive=True, group="pending")
    @reports_daemon_unavailable
    async def _ask_pending(self, session: Session) -> None:
        """Only a worker still reading what waits is replaced by a newer one: the answering starts in the same
        step that finds it (`_turn_here`)."""
        waiting = await self._service.conversations.pending_approvals(session.thread_id)
        if not waiting or session.thread_id != self._live.session.thread_id or self._busy:
            return
        with self._turn_here():
            decisions = {a.interrupt_id: await self._decide(a.request) for a in waiting}
            await self._turn(session, lambda: self._service.resume(session, decisions))

    async def _decide(self, request: dict[str, Any]) -> dict[str, Any]:
        """The user's answer to what the run waits for. A plugin the agent offers is installed here,
        with its tokens typed in the dialog, and the answer only says whether it was."""
        if is_plugin_offer(request):
            plugin = offered_plugin(request)
            installed = bool(await self._ask(RepositoryInstallScreen(self._service.repositories, offered=plugin)))
            if installed and isinstance(plugin, FoundServer):
                await self._set_up(plugin)
            return {"installed": installed}
        if is_plugin_setup(request):
            plugin = offered_plugin(request)
            if isinstance(plugin, FoundServer):
                await self._set_up(plugin, settings=True)
            return {"done": True}
        return await self._ask(_screen_for(request))

    async def _ask[T](self, screen: Screen[T]) -> T:
        """The dialog's answer; it goes when the run is answered elsewhere first (_drop_answered_elsewhere): an
        approval, a question, a plugin's install or setup."""
        self._asking = screen
        try:
            return await self.push_screen_wait(screen)
        finally:
            self._asking = None

    async def _set_up(self, plugin: FoundServer, settings: bool = False) -> None:
        """An installed plugin's setup, in the conversation: an email plugin's accounts, a channel's pairing, signing
        in. Opened later (open_plugin_setup, `settings`), its settings first when the version installed has fields of
        its own; right after it's installed they were just typed."""
        if settings and await self._has_settings(plugin.name):
            await self._ask_settings(plugin.name)
        if plugin.oauth:
            await self._ask(PluginSignInScreen(self._service.mcp, self._service.oauth, plugin.name, plugin.oauth))
        if plugin.email:
            await self._ask(EmailScreen(self._service.email, self._service.oauth, self._service.channels, plugin.name))
        if plugin.channel:
            await self._ask(ChannelSetupScreen(self._service.channels, plugin))

    async def _ask_settings(self, name: str) -> None:
        if await self._ask(PluginSettingsScreen(self._service.mcp, name)):
            self.notify(t("Saved {name}'s settings.", name=name))

    async def _has_settings(self, name: str) -> bool:
        return any(s.name == name and s.settings for s in await self._service.mcp.servers())

    @reports_daemon_unavailable
    async def refresh_thread(self) -> None:
        """The conversation's title under the app's, then the agent it's handed to, the skills pinned to it, the
        coding tasks running in the background and its background subagents working. The conversation shown joins
        the open ones (Ctrl+O)."""
        thread_id = self._live.session.thread_id
        if thread_id != self._inbox_id and thread_id not in self._opened:
            self._opened.append(thread_id)
        handoff = await self._service.conversations.agent(thread_id)
        pinned = await self._service.conversations.pinned(thread_id)
        model = await self._service.conversations.model(thread_id)
        running = await self._service.tasks.running()
        subagents = running_line(await self._service.subagents.list(thread_id))
        parts = [
            *([t("Anonymous")] if is_anonymous(thread_id) else []),
            await self._conversation_name(thread_id),
            *([t("talking to {agent} in {folder}", agent=handoff.name, folder=handoff.folder)] if handoff else []),
            *([t("pinned: {skills}", skills=", ".join(pinned))] if pinned else []),
            *([t("model: {model}", model=model.name)] if not model.main else []),
            *(task_line(task, thread_id) for task in running),
            *([subagents] if subagents else []),
        ]
        self.sub_title = " · ".join(parts)
        self.refresh_nav()
        await self.refresh_context()

    async def _conversation_name(self, thread_id: str) -> str:
        """The inbox, the conversation's title, or a new one's until its first message lists it."""
        if thread_id == self._inbox_id:
            return t("inbox")
        conversation = await self._service.conversations.get(thread_id)
        return conversation.title if conversation else t("new conversation")

    @reports_daemon_unavailable
    async def refresh_context(self) -> None:
        """How full the conversation's context is: after each reply, a handoff, or moving to another one."""
        thread_id = self._live.session.thread_id
        stats = await self._service.conversations.stats(thread_id)
        if thread_id == self._live.session.thread_id:
            self.query_one(ContextFuel).show(stats)

    @reports_daemon_unavailable
    async def refresh_agents(self) -> None:
        """The commands installed plugins' agents add, like /claude."""
        agents = await self._service.conversations.agents()
        self._agent_commands = agent_commands(agents)
        self._agents = {
            f"/{a.command}": a for a in agents if any(c.name == f"/{a.command}" for c in self._agent_commands)
        }
        self.query_one(CommandMenu).set_extra(self._agent_commands)

    @reports_daemon_unavailable
    async def refresh_language(self) -> None:
        """What shows after uses it, the footer's key bindings and the message box's hint at once; a screen open
        now keeps its labels until it's shown again."""
        i18n.use(await self._service.language.get())
        self.query_one(PromptInput).placeholder = self._placeholder()
        for screen in self.screen_stack:
            screen.refresh_bindings()

    def _placeholder(self) -> str:
        if self._can_record:
            return t("Message the assistant   (type / for commands, F3 to record)")
        return t("Message the assistant   (type / for commands)")

    @reports_daemon_unavailable
    async def refresh_title(self) -> None:
        self.title = await self._service.identity.name() or _DEFAULT_TITLE

    @reports_daemon_unavailable
    async def refresh_plugin_updates(self) -> None:
        await self._plugin_updates.refresh()

    @property
    def _chat(self) -> VerticalScroll:
        return self.query_one("#chat", VerticalScroll)

    @property
    def nav_state(self) -> NavState:
        """What every sidebar shows; a page reads it as it's built (page.py)."""
        return self._nav_state

    @property
    def sidebar_collapsed(self) -> bool:
        return self._preferences.sidebar_collapsed

    @work(exclusive=True, group="nav")
    @reports_daemon_unavailable
    async def refresh_nav(self) -> None:
        """The conversations open and the counts beside the pages, in the sidebar of the chat and of every page."""
        thread_id = self._live.session.thread_id
        self._nav_state = await read_nav(self._service, self._opened, thread_id, self._inbox_id)
        self._show_nav()

    def _show_nav(self) -> None:
        for screen in self.screen_stack:
            for sidebar in screen.query(Sidebar):
                sidebar.show(self._nav_state, self.sidebar_collapsed)

    def action_toggle_sidebar(self) -> None:
        """Collapsed, the sidebar shows each page by its glyph; kept for the next start."""
        self._preferences.set_sidebar_collapsed(not self.sidebar_collapsed)
        self._show_nav()

    def action_focus_sidebar(self) -> None:
        """Into the sidebar, and back to where the focus was."""
        sidebar = self.screen.query_one(Sidebar)
        if self.screen.focused is not sidebar:
            self._before_sidebar = self.screen.focused
            sidebar.focus()
        elif self._before_sidebar is not None and self._before_sidebar.is_attached:
            self._before_sidebar.focus()
        else:
            self.screen.focus_next()

    @reports_daemon_unavailable
    async def on_sidebar_picked(self, picked: Sidebar.Picked) -> None:
        """Chat goes back to the conversation shown, an open conversation to it, Settings to its first section (or
        stays on the one shown), and any other page opens as its slash command opens it."""
        target = picked.target
        if target == CHAT:
            await self._show_chat()
        elif target.startswith(OPEN):
            await self._show_chat()
            await self._resume(target.removeprefix(OPEN))
        elif target == SETTINGS:
            await self._show_settings()
        else:
            await self._commands[f"/{target}"]("")

    async def _show_page(self, page: PageScreen[Any]) -> None:
        """In place of the page open, if one is; Esc on it goes back to the chat. A page that picks a conversation
        (/conversations, /notifications, /subagents) shows it when it closes."""
        while isinstance(self.screen, PageScreen):
            await self.pop_screen()
        await self.push_screen(page, self._resume)

    async def _show_settings(self, key: str | None = None, section: SettingsSection | None = None) -> None:
        """Settings on that section's tab (its first without one); in place when Settings shows already, staying on the
        tab shown without one."""
        if isinstance(self.screen, SettingsScreen):
            if key is not None:
                await self.screen.show(key, section)
            return
        await self._show_page(SettingsScreen(self._settings_section, key or SETTINGS_SECTIONS[0], section))

    def _settings_command(self, key: str) -> Callable[[str], Awaitable[None]]:
        async def command(_: str) -> None:
            await self._show_settings(key)

        return command

    def _settings_section(self, key: str) -> SettingsSection:
        """A section of Settings by its key (nav.SETTINGS_SECTIONS), built when its tab first shows."""
        s = self._service
        sections: dict[str, Callable[[], SettingsSection]] = {
            "language": lambda: LanguageSection(s.language, self.refresh_language),
            "briefing": lambda: BriefingSection(s.proactive),
            "websearch": lambda: WebSearchSection(s.web_search),
            "sandbox": lambda: SandboxSection(s.sandbox),
            "email": lambda: EmailRecipientsSection(s.email),
            "startup": lambda: StartupSection(s.system),
            "profile": lambda: ProfileSection(s.memory),
            "model": lambda: ModelSection(s.model),
            "limits": lambda: SpendingLimitsSection(s.usage),
            "backups": lambda: BackupModelsSection(s.model),
            "prompt": lambda: PromptsSection(s.prompts),
            "audio": lambda: SpeechToTextSection(s.speech),
            "spoken": lambda: SpokenRepliesSection(s.speech),
            "plugins": lambda: PluginsSection(s.repositories, s.mcp, s.skills, s.channels, s.email, s.oauth),
            "mcp": lambda: McpSection(s.mcp, s.oauth, s.repositories),
            "skills": lambda: SkillsSection(s.skills, s.repositories),
            "import-skills": lambda: SkillImportsSection(s.skills),
            "host": lambda: HostSection(s.system),
            "context": lambda: ContextPartsSection(s.doctor),
            "keys": lambda: KeptKeysListSection(s.repositories),
            "sessions": lambda: SessionsSection(s.clients),
            "logs": lambda: LogsSection(s.logs),
            "doctor": lambda: DoctorSection(s.doctor, s.setup_check),
        }
        return sections[key]()

    async def _show_chat(self) -> None:
        while isinstance(self.screen, PageScreen):
            await self.pop_screen()
        self._prompt.focus()

    @reports_daemon_unavailable
    async def action_new_thread(self) -> None:
        await self._command_clear("")

    async def action_toggle_recording(self) -> None:
        if self._recorder.recording:
            await self._finish_recording()
            return
        if self._busy:
            self.notify(t("Wait for the current reply first."), severity="warning")
            return
        try:
            self._recorder.start()
        except RecordingUnavailableError as e:
            self.notify(str(e), severity="error")
            return
        self._status.show(t("Recording, F3 to send"))

    async def _finish_recording(self) -> None:
        audio, seconds = self._recorder.stop()
        self._status.clear()
        if seconds < _MIN_RECORDING_SECONDS:
            self.notify(t("Recording too short, nothing sent."), severity="warning")
            return
        await self._send("", [Attachment(name="recording.wav", media_type="audio/wav", data=audio)])

    @property
    def _status(self) -> StatusLine:
        return self.query_one("#status", StatusLine)

    async def _command_anon(self, _: str) -> None:
        """A new anonymous conversation: nothing in it is remembered, and closing it deletes it."""
        await self._start_new(anonymous=True)
        self.notify(
            t(
                "Started an anonymous conversation: nothing in it is remembered. /close deletes it, and so do "
                "{minutes} minutes without activity.",
                minutes=settings.anonymous_idle_minutes,
            )
        )

    async def _start_new(self, anonymous: bool = False) -> None:
        still_running = self._busy
        self._stop_showing_turn()
        await self._live.start_new(leave_running=still_running, anonymous=anonymous)
        await self.refresh_thread()
        await self._chat.remove_children()

    async def _command_clear(self, _: str) -> None:
        still_running = self._busy
        await self._start_new()
        self.notify(
            t("Started a new conversation. The previous reply keeps running; you'll be notified when it's done.")
            if still_running
            else t("Started a new conversation.")
        )

    async def _command_inbox(self, _: str) -> None:
        """Back to the inbox, shown as the list of conversations rather than its own messages."""
        still_running = self._busy
        self._stop_showing_turn()
        await self._live.go_inbox(leave_running=still_running)
        self._inbox_id = self._live.session.thread_id
        await self.refresh_thread()
        await self._chat.remove_children()
        await self._follow_in_progress()
        self.notify(
            t("In the inbox: the next message goes where it belongs. The previous reply keeps running.")
            if still_running
            else t("In the inbox: the next message goes where it belongs.")
        )

    async def _command_move(self, _: str) -> None:
        """Asks in the inbox where the last message it sent on goes instead, and goes there."""
        if self._busy:
            self.notify(t("The assistant is still working on the last message."), severity="warning")
            return
        if self._live.session.thread_id != self._inbox_id:
            await self._command_inbox("")
        self._run_move()

    @work(exclusive=True, group="turn")
    async def _run_move(self) -> None:
        session = replace(self._live.session)
        with self._turn_here():
            try:
                await self._turn(session, lambda: self._service.move_dispatched(session))
            except DaemonUnavailableError as e:
                self._status.clear()
                self.notify(str(e), severity="error", timeout=10)

    async def _command_conversations(self, _: str) -> None:
        screen = ConversationsScreen(self._service.conversations, self._live.session.thread_id)
        await self._show_page(screen)

    async def _command_close(self, _: str) -> None:
        """Takes the conversation shown off the ones open here and shows the one opened before it, or the inbox after
        the last; a reply running there keeps going, as when it's closed from /open. An anonymous one is deleted."""
        shown = self._live.session.thread_id
        if shown == self._inbox_id:
            self.notify(t("The inbox can't be closed: /open lists the conversations open here."), severity="warning")
            return
        others = [thread_id for thread_id in self._opened if thread_id != shown]
        if others:
            await self._resume(others[-1])
        # None is left, or that one is gone (an anonymous one left idle).
        if self._live.session.thread_id == shown:
            await self._command_inbox("")
        await self._take_off(shown)
        self.refresh_nav()

    async def _take_off(self, thread_id: str) -> None:
        """Off the conversations open here, which this app isn't on any more; an anonymous one goes for good."""
        if thread_id in self._opened:
            self._opened.remove(thread_id)
        if is_anonymous(thread_id):
            self._live.forget_left(thread_id)
            await self._service.conversations.close(thread_id)

    async def _command_open(self, _: str) -> None:
        screen = OpenConversationsScreen(
            self._service, self._opened, self._live.session.thread_id, self._inbox_id, self._take_off
        )
        self.push_screen(screen, self._after_open)

    async def _after_open(self, thread_id: str | None) -> None:
        """Conversations may have been closed there: the sidebar lists them no more."""
        self.refresh_nav()
        await self._resume(thread_id)

    @reports_daemon_unavailable
    async def action_open_conversations(self) -> None:
        await self._command_open("")

    async def _command_subagents(self, arg: str) -> None:
        """/subagents shows this conversation's; /subagents all every conversation's."""
        screen = SubagentsScreen(
            self._service.subagents,
            self._service.tasks,
            self._service.conversations,
            self._live.session.thread_id,
            _screen_for,
            everywhere=arg.strip().lower() == "all",
        )
        await self._show_page(screen)

    async def _command_notifications(self, _: str) -> None:
        screen = NotificationsScreen(
            self._service.notifications, self._service.jobs, self._open_home, self._open_health
        )
        await self._show_page(screen)

    @work(group="pages")
    async def _open_home(self) -> None:
        """Home in the Notifications page's place: as the app's own work, so the page that asked has finished
        handling its button before it's closed."""
        await self._command_home("")

    @work(group="pages")
    async def _open_health(self) -> None:
        """Settings' health check in the Notifications page's place, as Home is."""
        await self._show_settings("doctor")

    async def _command_alerts(self, _: str) -> None:
        await self._show_page(AlertsScreen(self._service.alerts, self._open_alert))

    @work(group="pages")
    @reports_daemon_unavailable
    async def _open_alert(self, alert: Alert) -> None:
        """Its MCP server, skill or health check cause, picked, or the briefing's settings, in the Alerts page's
        place: as the app's own work, so the Alerts page that asked has finished handling its button before it's
        closed."""
        service = self._service
        if alert.area == "mcp":
            await self._show_settings("mcp", McpSection(service.mcp, service.oauth, service.repositories, alert.name))
        elif alert.area == "skill":
            await self._show_settings("skills", SkillsSection(service.skills, service.repositories, alert.name))
        elif alert.area == "proactive":
            await self._show_settings("briefing")
        elif alert.kind == "context":
            await self._show_settings("doctor")
        else:
            await self._show_settings("doctor", DoctorSection(service.doctor, service.setup_check, selected=alert.name))

    @reports_daemon_unavailable
    async def _resume(self, thread_id: str | None) -> None:
        if thread_id is None or thread_id == self._live.session.thread_id:
            return
        still_running = self._busy
        try:
            await self._live.resume(thread_id, leave_running=still_running)
        except ConversationError as e:
            self.notify(str(e), severity="error")
            return
        self._stop_showing_turn()
        await self.refresh_thread()
        await self._show_history(thread_id)
        self.notify(
            t("Resumed the conversation. The previous reply keeps running.")
            if still_running
            else t("Resumed the conversation.")
        )
        self._answer_pending()

    async def action_paste(self) -> None:
        """A copied file or screenshot is attached to the next message; text goes in the box."""
        try:
            pasted = await clipboard.paste()
        except (clipboard.ClipboardError, FileNotFoundError) as e:
            self.notify(str(e), severity="error")
            return
        if isinstance(pasted, str):
            self.query_one("#prompt", Input).insert_text_at_cursor(pasted)
        else:
            await self._attachment_bar.add(pasted)

    async def on_prompt_input_files_dropped(self, message: PromptInput.FilesDropped) -> None:
        for path in message.paths:
            await self._command_attach(str(path))

    async def action_remove_attachment(self) -> None:
        await self._attachment_bar.remove_last()

    async def _command_attach(self, arg: str) -> None:
        try:
            attachment = load_attachment(arg)
        except FileNotFoundError as e:
            self.notify(str(e), severity="error")
            return
        await self._attachment_bar.add(attachment)

    async def _command_mouse(self, arg: str) -> None:
        """/mouse toggles; /mouse on or off sets it. Saved for the next start either way."""
        if arg not in ("", "on", "off"):
            self.notify(t("Use /mouse, /mouse on or /mouse off."), severity="warning")
            return
        on = not self._preferences.mouse if not arg else arg == "on"
        self._preferences.set_mouse(on)
        status = self.query_one(MouseStatus)
        if switch_mouse(self, on):
            status.show(on)
            self.notify(t("Mouse on.") if on else t("Mouse off."))
        else:
            status.show(status.active, pending=on)
            later = (
                t("Mouse on from the next start. Restart the app to apply it.")
                if on
                else t("Mouse off from the next start. Restart the app to apply it.")
            )
            self.notify(later, severity="warning")

    async def _command_name(self, arg: str) -> None:
        if not arg:
            name = await self._service.identity.name()
            self.notify(
                t("The assistant is called {name}.", name=name)
                if name
                else t("The assistant has no name yet: /name <name>.")
            )
            return
        try:
            name = await self._service.identity.rename(arg)
        except InvalidNameError as e:
            self.notify(str(e), severity="error")
            return
        self.notify(t("Renamed to {name}. It takes effect from your next message.", name=name))

    async def _command_language(self, arg: str) -> None:
        """/language opens Settings' Language tab; /language es sets it, for every app."""
        if not arg:
            await self._show_settings("language")
            return
        try:
            chosen = await self._service.language.set(arg)
        except LanguageError as e:
            self.notify(str(e), severity="error")
            return
        await self.refresh_language()
        self.notify(t("Language set to {language}.", language=chosen))

    async def _command_pin(self, arg: str) -> None:
        thread_id = self._live.session.thread_id
        if not arg:
            pinned = await self._service.conversations.pinned(thread_id)
            self.notify(
                t("Pinned: {skills}.", skills=", ".join(pinned)) if pinned else t("No skills pinned: /pin <skill>.")
            )
            return
        try:
            await self._service.conversations.pin(thread_id, arg)
        except SkillError as e:
            self.notify(str(e), severity="error")
            return
        self.notify(t("Pinned {skill} to this conversation. It takes effect from your next message.", skill=arg))

    async def _command_unpin(self, arg: str) -> None:
        if not arg:
            self.notify(t("Which skill? /unpin <skill>."), severity="warning")
            return
        await self._service.conversations.unpin(self._live.session.thread_id, arg)
        self.notify(t("Unpinned {skill}. It takes effect from your next message.", skill=arg))

    async def _command_use(self, arg: str) -> None:
        """`/use <model>` answers with it in this conversation from the next message, `/use main` with the main model;
        alone it picks one of the models it can answer with."""
        if arg:
            await self._use_model("" if arg.lower() == "main" else arg)
            return
        try:
            offered = await self._service.conversations.models()
        except ModelChangeError as e:
            self.notify(str(e), severity="error")
            return
        current = await self._service.conversations.model(self._live.session.thread_id)
        lines = model_lines(offered, current)
        question = {"question": t("The model this conversation answers with"), "options": list(lines)}
        self.push_screen(QuestionScreen(question), lambda answer: self._picked_model(lines, answer))

    async def _picked_model(self, lines: dict[str, str], answer: dict[str, Any] | None) -> None:
        if answer and answer.get("choices"):
            await self._use_model(lines[answer["choices"][0]])

    @reports_daemon_unavailable
    async def _use_model(self, model: str) -> None:
        try:
            changed = await self._service.conversations.set_model(self._live.session.thread_id, model)
        except (ModelChangeError, ConversationError) as e:
            self.notify(str(e), severity="error")
            return
        self.notify(t("This conversation answers with {model} from your next message.", model=changed.name))

    def model_changed(self, changed: dict[str, Any]) -> None:
        """A conversation's model changed: the note it left shows in it here, unless a turn here is showing."""
        if changed["thread_id"] == self._live.session.thread_id and changed.get("noted") and not self._busy:
            self._chat.mount(ModelChangedNote(changed.get("name", "")))
            self._chat.scroll_end(animate=False)

    async def _command_agent(self, name: str, arg: str) -> None:
        """`/claude <folder>` hands the conversation to the agent, `/claude off` back; alone it picks the folder."""
        agent = self._agents[name]
        if arg == "off":
            await self._service.conversations.take_back(self._live.session.thread_id)
            self.notify(t("The assistant answers again from your next message."))
            await self.refresh_thread()
        elif not arg:
            screen = AgentFolderScreen(self._service.conversations, agent.name)
            self.push_screen(screen, lambda folder: self._hand_to(agent, folder))
        else:
            await self._hand_to(agent, arg)

    @reports_daemon_unavailable
    async def _hand_to(self, agent: Agent, folder: str | None) -> None:
        """The inbox sends every message on, so in it the agent gets a new conversation."""
        if folder is None:
            return
        if self._live.session.thread_id == self._inbox_id:
            await self._command_clear("")
        try:
            handoff = await self._service.conversations.hand_to(self._live.session.thread_id, agent.command, folder)
        except HandoffError as e:
            self.notify(str(e), severity="error")
            return
        self.notify(
            t("{agent} answers from your next message, working in {folder}.", agent=handoff.name, folder=handoff.folder)
        )
        await self.refresh_thread()

    async def _command_get_to_know_me(self, _: str) -> None:
        """In a conversation of its own."""
        await self._command_clear("")
        await self._send(GET_TO_KNOW_ME, [])

    async def _command_about_you(self, _: str) -> None:
        self._about_you()

    @work(group="about-you", exclusive=True)
    @reports_daemon_unavailable
    async def _about_you(self) -> None:
        """The About you step, then the plugins it suggests until the user is done: each picked goes to the usual
        install, then to its setup (an email account, signing in)."""
        suggestions = await self.push_screen_wait(AboutYouScreen(self._service.memory))
        installed: set[str] = set()
        while suggestions:
            plugin = await self.push_screen_wait(SuggestedPluginsScreen(suggestions, installed))
            if plugin is None:
                return
            if await self.push_screen_wait(RepositoryInstallScreen(self._service.repositories, offered=plugin)):
                installed.add(plugin.name)
                if isinstance(plugin, FoundServer):
                    await self._set_up(plugin)

    async def _command_help(self, _: str) -> None:
        keys = [
            t("F3 record voice"),
            t("F4 collapse or expand the sidebar"),
            t("F5 move to the sidebar and back"),
            t("Ctrl+N new conversation"),
            t("Ctrl+O open conversations"),
            t("Ctrl+Q quit"),
        ]
        body = "\n".join(help_lines(self._agent_commands))
        commands, keys_label = t("Commands"), t("Keys:")
        await self._chat.mount(SystemNote(f"## {commands}\n\n```\n{body}\n```\n\n**{keys_label}** {', '.join(keys)}"))

    async def _command_jobs(self, _: str) -> None:
        await self._show_page(JobsScreen(self._service.jobs))

    async def _command_devices(self, _: str) -> None:
        await self._show_page(DevicesScreen(self._service.devices))

    async def _command_files(self, _: str) -> None:
        await self._show_page(FilesScreen(self._service.files))

    async def _command_folder(self, _: str) -> None:
        """The folder the conversation is handed to, or the home folder beside one that isn't."""
        thread_id = self._live.session.thread_id
        handoff = await self._service.conversations.agent(thread_id)
        folders = self._service.folders
        folder = folders.handed(thread_id) if handoff else folders.home()
        title = (
            t("Files of {agent} in {folder}", agent=handoff.name, folder=handoff.folder)
            if handoff
            else t("Your home folder")
        )
        await self._show_page(FolderScreen(folder, folders, title))

    async def _command_usage(self, _: str) -> None:
        await self._show_page(UsageScreen(self._service.usage))

    async def _command_home(self, _: str) -> None:
        await self._show_page(HomeScreen(self._service.home, self._plugins_with_tools, self._service.proactive))

    async def _plugins_with_tools(self) -> HomePlugins:
        """The plugins a Home section may read: those with tools, and those of them that list their day."""
        found = [s for s in await self._service.mcp.servers() if s.transport != "none"]
        return HomePlugins([s.name for s in found], [s.name for s in found if s.lists_today])

    async def _command_quit(self, _: str) -> None:
        self.exit()


def _attachment_label(attachments: list[Attachment]) -> str:
    return t("🎤 voice message") if any(a.media_type.startswith("audio/") for a in attachments) else t("(attachment)")


def _screen_for(request: dict[str, Any]) -> ApprovalScreen | QuestionScreen | FormScreen:
    """What the run waits for: a question with options, a server's form, or an approval."""
    if is_question(request):
        return QuestionScreen(request)
    if is_form(request):
        return FormScreen(request)
    return ApprovalScreen(request)
