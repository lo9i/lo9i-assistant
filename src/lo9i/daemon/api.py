"""The daemon's HTTP API. Commands are plain requests; a run's events stream as Server-Sent Events."""

import contextlib
import json
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass, replace
from functools import partial
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, Response
from pydantic import AwareDatetime, BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from lo9i.core.agent import (
    AboutYou,
    AboutYouStatus,
    Agent,
    AgentFolders,
    AgentSubagent,
    Alert,
    AlertArea,
    AssistantService,
    BackgroundItem,
    BackgroundSubagent,
    BackupModelStatus,
    ChangedFileError,
    ChannelNotConnectedError,
    ChannelStatus,
    ClipboardError,
    Conversation,
    ConversationBusyError,
    ConversationContext,
    ConversationError,
    ConversationModel,
    ConversationStats,
    Decoding,
    DeletingOffError,
    DoctorPage,
    EmailAccount,
    EmailAccountNotFoundError,
    EmailError,
    EmailProvider,
    Episode,
    Fact,
    FileDiff,
    FilePreview,
    FileUnavailableError,
    FolderChanges,
    FolderContents,
    FolderError,
    FolderListing,
    FolderRefresh,
    HandedFolderError,
    Handoff,
    HandoffError,
    HomePage,
    HomeSection,
    HomeSectionsError,
    Importables,
    ImportOutcome,
    InstalledFromRepository,
    InvalidNameError,
    InvalidSearchKeyError,
    Job,
    JobError,
    KeptKeys,
    Language,
    LanguageError,
    LoopNotFoundError,
    LoopStatus,
    McpProbe,
    McpServer,
    McpServerChanges,
    McpServerError,
    McpServerStatus,
    MemoryEditError,
    MemoryNotFoundError,
    MemorySnapshot,
    MissingPathError,
    ModelChangeError,
    ModelOption,
    ModelProvider,
    ModelSettingsError,
    ModelStatus,
    NotHandedError,
    Notification,
    PanelFolder,
    Pasted,
    PluginSettings,
    PluginUpdate,
    ProactivePage,
    ProactiveSettings,
    PromptEditError,
    PromptSection,
    ReceivedMessage,
    Repository,
    RepositoryContents,
    RepositoryError,
    RepositoryPlugins,
    RunningTask,
    SandboxStatus,
    SandboxUnavailableError,
    SavedFile,
    Sent,
    ServerValues,
    Session,
    SessionNotFoundError,
    SetupItem,
    SetupReport,
    ShownCall,
    ShownMessage,
    SignedIn,
    SignInError,
    Skill,
    SkillError,
    SkillSummary,
    SpeechSettingsError,
    SpeechStatus,
    SpendingStatus,
    SpokenReplies,
    StartingContext,
    SubagentDetails,
    SubagentError,
    SubagentNotFoundError,
    Suggested,
    SynthesisError,
    TasksBesideError,
    TaskSession,
    TaskSessionDetails,
    TokenReport,
    UnknownPromptError,
    UploadedFile,
    UsageReport,
    VoiceCallError,
    VoiceCallSettings,
    VoiceChoiceError,
    VoiceKeyError,
    WebSearchStatus,
)
from lo9i.core.agent.plugin_router import PluginRouterSaved
from lo9i.core.anonymous import is_anonymous
from lo9i.core.channels.chat.conversations import ChannelChats
from lo9i.core.channels.chat.port import ChatLimits
from lo9i.core.config import settings
from lo9i.core.conversation.checks import Check
from lo9i.core.conversation.dispatch_setting import DispatchSetting, DispatchSettingError
from lo9i.core.conversation.held import from_app
from lo9i.core.events import ApprovalRequired
from lo9i.core.i18n import Said, Texts, holds_said, message, said
from lo9i.core.integrations.email import providers as email_presets
from lo9i.core.logs import (
    MAX_LINES,
    LogEntry,
    LogLevel,
    LogLevelError,
    LogOptions,
    LogPage,
    LogQuery,
    LogQueryError,
    LogSource,
    log_options,
)
from lo9i.core.mcp import install as server_install
from lo9i.core.mcp.badges import PluginBadges
from lo9i.core.mcp.owner_approval import NotApprovedError
from lo9i.core.mcp.page_items import PageItem, PageItemsError
from lo9i.core.memory.about_you import HelpTopic, ReplyLength
from lo9i.core.memory.profile import MAX_ITEMS, Section
from lo9i.core.plugin_router.setting import PluginRouterSetting, PluginRouterSettingError
from lo9i.core.proactive.schedule import Work
from lo9i.core.repositories import contents, listed
from lo9i.core.repositories.known import EXTRAS
from lo9i.core.speech.transcriber import TranscriptionError
from lo9i.core.usage.limits import SpendingLimits, SpendingLimitsError
from lo9i.core.voice.realtime import RealtimeError
from lo9i.daemon import host
from lo9i.daemon.approvals import add_approval_routes
from lo9i.daemon.attached import attachments_of
from lo9i.daemon.auth import (
    DeviceCookie,
    DeviceStreams,
    add_device_routes,
    channel_of,
    device_of,
    is_trusted,
    on_this_computer,
    require_device,
)
from lo9i.daemon.channel_runs import ChannelRuns
from lo9i.daemon.clients import ClientRegistry
from lo9i.daemon.disk import add_disk_routes
from lo9i.daemon.follows import StreamFollows, StreamKey, log_source, run_source
from lo9i.daemon.launchd import StartupError
from lo9i.daemon.migration import EXPORTS, add_migration_routes
from lo9i.daemon.page_cards import add_page_card_routes
from lo9i.daemon.page_questions import add_page_question_routes
from lo9i.daemon.passkeys import add_passkey_routes
from lo9i.daemon.plugin_calls import add_plugin_call_routes
from lo9i.daemon.plugin_notices import add_plugin_notice_routes
from lo9i.daemon.processes import add_process_routes
from lo9i.daemon.runs import Run, RunHub
from lo9i.daemon.settings_cards import add_settings_card_routes
from lo9i.daemon.shutdown import Ending
from lo9i.daemon.sign_in import add_sign_in_routes
from lo9i.daemon.voice_calls import VoiceCalls
from lo9i.daemon.web_ui import BUILD_DIR, add_web_ui, frame_ancestors, is_web_ui
from lo9i.daemon.work_conversations import add_work_conversation_routes
from lo9i.protocol import (
    CLIENT_HEADER,
    CLIENT_ID_HEADER,
    END,
    LANGUAGE_HEADER,
    ConnectedClient,
    HostStatus,
    NoEndingError,
    PendingEnding,
    ShutdownStatus,
    StartupStatus,
    StopRefusedError,
    UpdateError,
    UpdateStatus,
)


class Approvals(BaseModel):
    channel: str
    decisions: dict[str, dict[str, Any]]


class SubagentAnswer(BaseModel):
    interrupt_id: str
    decision: dict[str, Any]


class SubagentAnswered(BaseModel):
    # False when it no longer waits for that: answered already, or it ended.
    answered: bool


class BraveKey(BaseModel):
    key: str


class ChannelItems(BaseModel):
    items: list[SetupItem]


class DeliveryResult(BaseModel):
    # Empty when the channel carried out the operation; otherwise why it couldn't.
    error: str = ""
    # The id of the message it sent, for a `send`: the one later edits name.
    message: str = ""
    # Every message a `send` took, when it went to several chats (the user's own chat on Telegram: a copy in each
    # paired account), so replying to any of them goes on in its conversation; empty means just `message`.
    messages: list[str] = []


class ChannelPress(BaseModel):
    """A button pressed in a chat: the button's data, on `message` whose text is `text`."""

    chat: str
    message: str
    text: str = ""
    data: str


class ChannelCommand(BaseModel):
    # Without its slash: clear, start, pin, unpin, or an agent's (claude).
    command: str
    # What follows it: a skill's name, an agent's folder, or off.
    text: str = ""
    # The chat it was sent in and the message it replies to, when the channel has one: /pin and /unpin then change
    # that message's conversation.
    chat: str = ""
    reply_to: str = ""


class CommandReply(BaseModel):
    text: str


class EmailSettings(BaseModel):
    # What the user calls the account; the sender address when empty.
    label: str = ""
    host: str
    port: int
    username: str
    # Empty when changing an account keeps its saved password.
    password: str
    sender: str
    # Reading mail; empty for sending only.
    imap_host: str = ""
    imap_port: int = 993
    # The email plugin whose provider it's connected with; "" for servers entered by hand. Only
    # read when adding an account: an account stays with its plugin.
    plugin: str = ""


class NewMailAlerts(BaseModel):
    # An installed chat channel, or "" for none.
    channel: str


class EmailAccountName(BaseModel):
    label: str


class EmailSignIn(BaseModel):
    # google or microsoft.
    provider: str
    # The user's own OAuth app; the secret is typed in the dialog and stays in the daemon. Empty: the app an account
    # signing in again used, else lo9i's own for the provider (Microsoft), which takes only a localhost redirect.
    client_id: str = ""
    client_secret: str = ""
    # Where the provider sends the browser back: the web app's /app/oauth page.
    redirect_uri: str
    address: str
    label: str = ""
    # Signing an existing account in again.
    account_id: str = ""
    # The email plugin a new account belongs to.
    plugin: str = ""


class SignInPage(BaseModel):
    url: str


class SignInCode(BaseModel):
    state: str
    code: str


class McpSignInStart(BaseModel):
    # Where the server's authorization server sends the browser back: the web app's /app/oauth page.
    redirect_uri: str


class PluginSignInStart(BaseModel):
    # The user's OAuth app; the secret is typed in the dialog and stays in the daemon. An empty client ID signs
    # in again with the app the plugin signed in with.
    client_id: str = ""
    client_secret: str = ""
    # Where the provider sends the browser back: the web app's /app/oauth page.
    redirect_uri: str


class PluginSettingsChange(BaseModel):
    # New values by field key; a field left out keeps its value, and so does a secret one given empty.
    values: dict[str, str] = {}
    # Secret fields to empty, which an empty value keeps.
    clear: list[str] = []


class PluginUpdateValues(BaseModel):
    # Values for the fields the new version asks for, by key; the kept ones stay for the rest.
    values: dict[str, str] = {}


class EmailRecipients(BaseModel):
    addresses: list[str]


class ModelChange(BaseModel):
    provider: str
    # The provider's fields by key (ModelProvider.fields). A secret left empty keeps the saved one
    # when the provider stays the same.
    values: dict[str, str] = {}
    model: str
    worker_model: str


class BackupModelAdd(BaseModel):
    provider: str
    # The provider's fields by key; on the main model's provider, those left empty take the main model's.
    values: dict[str, str] = {}
    model: str


class BackupModelOrder(BaseModel):
    # The backups' ids in the order they're tried; those left out go after them.
    ids: list[str]


class ModelValues(BaseModel):
    provider: str
    # The provider's fields by key; a secret left empty uses the saved one for the same provider.
    values: dict[str, str] = {}


class SpeechChange(BaseModel):
    model: str
    languages: list[str]
    # accurate or fast; left out, it stays as it is.
    decoding: Decoding | None = None


class SpokenRepliesChange(BaseModel):
    spoken_replies: SpokenReplies
    voice: str


class FollowRun(BaseModel):
    run_id: str
    # How many of the run's events the client has: its events after them are sent.
    after: int = 0


class FollowLog(BaseModel):
    name: str
    level: LogLevel | None = None
    component: str = ""
    lines: Annotated[int, Field(ge=1, le=MAX_LINES)] = 100


class SpeakRequest(BaseModel):
    text: str
    # Empty: the reply voice from the settings.
    voice: str = ""


class LogLevelSetting(BaseModel):
    # The lowest level the daemon records.
    level: LogLevel


class LogLevelChange(BaseModel):
    # Checked by the service, which says what the choices are.
    level: str


class LanguageSetting(BaseModel):
    # auto follows each browser's language in the web app, and is English elsewhere.
    language: Language


class LanguageChange(BaseModel):
    # Checked by the service, which says what the choices are.
    language: str


class PromptText(BaseModel):
    text: str


class HomeRefresh(BaseModel):
    # Even when the last refresh is fresh (the Refresh button).
    force: bool = False


class HomeSections(BaseModel):
    sections: list[HomeSection]


class LoopClosing(BaseModel):
    status: LoopStatus
    # Mute the loop's kind too: nothing of it is suggested again.
    stop_suggesting: bool = False


class MutedKind(BaseModel):
    kind: str
    muted: bool = True


class SkillChange(BaseModel):
    description: str
    instructions: str


class SkillImport(BaseModel):
    # Importable.id of each skill the user picked.
    ids: list[str]
    # A skill with the same name is replaced instead of the import getting another name.
    replace: bool = False


class RepositoryAddress(BaseModel):
    # The apps leave it out: plugins come from the assistant's own extras.
    url: str = EXTRAS


class ProfileItems(BaseModel):
    items: list[str] = Field(max_length=MAX_ITEMS)


class ProfileOrder(BaseModel):
    sections: list[Section]


class PluginUpdateChecks(BaseModel):
    enabled: bool


class FileEdit(BaseModel):
    """A file of the folder panel edited: its whole text, and the version it was read as."""

    text: str
    version: str


class FolderDeleting(BaseModel):
    enabled: bool


class SandboxSwitch(BaseModel):
    enabled: bool


class FileCount(BaseModel):
    total: int


class FilePaths(BaseModel):
    # Paths as the Files list gives them; the apps send a page's worth at most.
    paths: list[str] = Field(max_length=200)


class DeletedFiles(BaseModel):
    deleted: list[str]


class ServerValuesBody(BaseModel):
    name: str
    # Values for the server's fields (env values or headers); secrets, never shown again.
    values: dict[str, str] = {}


class Removed(BaseModel):
    # What the removed plugin left kept (its keys, its private repository's token), for the apps to
    # ask whether to keep it; None when nothing is.
    kept: KeptKeys | None = None


class RepositoryUrl(BaseModel):
    url: str


class RepositoryAdd(BaseModel):
    url: str
    # For a private repository: a token that can read it, kept encrypted and never shown again.
    token: str = ""


class RepositoryInstall(BaseModel):
    url: str = EXTRAS
    skills: list[str] = []
    servers: list[ServerValuesBody] = []


class JobChange(BaseModel):
    """What's left out stays as it is."""

    enabled: bool | None = None
    title: str | None = None


class CancelledRuns(BaseModel):
    cancelled: int


class JobRunReply(BaseModel):
    """A job run's whole reply; its record keeps only the end of it."""

    text: str


class McpServerSettings(BaseModel):
    name: str
    # Either command (a local server) or url (a remote one).
    command: str = ""
    args: list[str] = []
    env: dict[str, str] = {}
    url: str = ""
    headers: dict[str, str] = {}
    trusted: bool = False
    include: list[str] = []
    exclude: list[str] = []

    def server(self) -> McpServer:
        return McpServer(**self.model_dump())


class McpServerChange(BaseModel):
    """Fields to change; the ones left out keep their value."""

    command: str | None = None
    args: list[str] | None = None
    env: dict[str, str] | None = None
    url: str | None = None
    headers: dict[str, str] | None = None
    enabled: bool | None = None
    trusted: bool | None = None
    include: list[str] | None = None
    exclude: list[str] | None = None
    resources: bool | None = None
    prompts: bool | None = None


class AssistantName(BaseModel):
    name: str


class Ok(BaseModel):
    ok: bool = True


class NewThread(BaseModel):
    # Nothing in it is remembered, and it's deleted when it's closed or left idle (core/anonymous.py).
    anonymous: bool = False


class ThreadCreated(BaseModel):
    thread_id: str


class MemoryText(BaseModel):
    text: str


class FactBasic(BaseModel):
    basic: bool


class AboutYouAnswers(BaseModel):
    """The About you step's answers; only the name is required."""

    name: str = Field(min_length=1, max_length=200)
    language: str = Field(default="", max_length=100)
    reply_length: ReplyLength | None = None
    help_with: list[HelpTopic] = Field(default_factory=list)
    other_help: str = Field(default="", max_length=500)
    email: str = Field(default="", max_length=320)

    def answers(self) -> AboutYou:
        return AboutYou(self.name, self.language, self.reply_length, self.help_with, self.other_help, self.email)


@dataclass(frozen=True)
class AboutYouSaved:
    # The extras' plugins for what the user wants help with, not installed here, by topic.
    suggestions: list[Suggested]


class ConversationAgent(BaseModel):
    # The agent the conversation is handed to; None while the assistant answers.
    handoff: Handoff | None = None


class HandTo(BaseModel):
    # The agent's command, without the slash: "claude".
    command: str
    folder: str


class AgentMessageEdit(BaseModel):
    # What the message says instead; its files stay.
    text: str


class TaskMessageSent(BaseModel):
    # "taken": the agent has it, and gets to it between its steps; "later": it goes as the next task once the one
    # running ends; "started": it started the next task.
    sent: Sent


class PinnedSkills(BaseModel):
    # In the order they were pinned.
    skills: list[str]


class ModelPick(BaseModel):
    # One of /models' ids; "" for the main model (Settings → Model).
    model: str


class ConversationModels(BaseModel):
    # The main model's id, which a conversation answers with until another is picked.
    main: str
    models: list[ModelOption]


class RunStarted(BaseModel):
    run_id: str


class Dispatching(BaseModel):
    channel: str
    # What the message said, announced with the run so other clients show it, and for a coding task the assistant
    # moved out of the inbox, the agent it's for (the Dispatched event's `brief`).
    text: str = ""
    brief: str = ""
    # The quick exchange the inbox carried with it (the Dispatched event's `carried`), announced too.
    carried: str = ""


class Moving(BaseModel):
    channel: str
    # The message to move, from the inbox's record of it; empty for the last one the inbox sent on.
    id: str = ""


class Routed(BaseModel):
    # The conversation it continues; empty for the new one.
    thread_id: str


class ConversationsContaining(BaseModel):
    thread_ids: list[str]


class RunInProgress(BaseModel):
    run_id: str
    thread_id: str
    channel: str
    # As announced in its `run` event: the client that started it, what the user wrote, the notice of a follow-up,
    # for a coding task the assistant wrote instead, the agent it's for, and for a run kept while an update
    # installed, the id its Held event gave, whether `text` is messages a handed-off agent hadn't taken, sent
    # again, and the quick exchange the inbox carried with a message it sent on.
    client_id: str = ""
    text: str = ""
    notice: str = ""
    brief: str = ""
    held: str = ""
    resent: bool = False
    carried: str = ""

    @classmethod
    def of(cls, run: Run) -> "RunInProgress":
        return cls(
            run_id=run.id,
            thread_id=run.thread_id,
            channel=run.channel,
            client_id=run.client_id,
            text=run.text,
            notice=run.notice,
            brief=run.brief,
            held=run.held,
            resent=run.resent,
            carried=run.carried,
        )


class ShownConversation(BaseModel):
    """A conversation as a client opens it while its runs may be in progress."""

    # Its messages up to the first run in progress, which `runs` shows from its start, then those kept while an
    # update installs (`held`).
    messages: list[ShownMessage]
    runs: list[RunInProgress]


class CancelResult(BaseModel):
    cancelled: bool


class VoiceCallKey(BaseModel):
    key: str


class VoiceCallVoice(BaseModel):
    voice: str


class VoiceCallOffer(BaseModel):
    # The browser's WebRTC SDP offer.
    sdp: str


class VoiceCallAnswer(BaseModel):
    """OpenAI's SDP answer, which completes the browser's peer connection, and the call's id, to hang up."""

    call_id: str
    sdp: str


class VoiceCallEnded(BaseModel):
    # False: no such call was on.
    ended: bool


# How the OpenAPI schema describes a route that answers with audio.
_WAV: dict[int | str, dict[str, Any]] = {200: {"content": {"audio/wav": {}}}}

# How the OpenAPI schema describes a route that answers with a file.
_FILE: dict[int | str, dict[str, Any]] = {200: {"content": {"application/octet-stream": {}}}}

# How the OpenAPI schema describes a route that answers with Server-Sent Events.
_EVENT_STREAM: dict[int | str, dict[str, Any]] = {200: {"content": {"text/event-stream": {}}}}


# Host names a browser may use for the localhost port. Anything else is a page on another site
# whose domain was pointed at 127.0.0.1 (DNS rebinding).
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def create_app(
    service: AssistantService,
    hub: RunHub,
    startup: Any = None,
    shutdown: Any = None,
    web_ui: Path = BUILD_DIR,
    logs: Mapping[str, LogSource] | None = None,
    streams: DeviceStreams | None = None,
    updates: Any = None,
    chats: ChannelChats | None = None,
    voice_calls: VoiceCalls | None = None,
    cookie: DeviceCookie | None = None,
) -> FastAPI:
    """`streams` is shared with the pages app, so revoking a device also closes its pages' WebSockets; `chats`,
    with the daemon's runs kept while an update installed, which it runs again in the chats they came from;
    `voice_calls`, with the daemon, which hangs them up when it stops; `cookie`, the browsers' device cookie, named
    after the installation."""
    app = FastAPI(title="lo9i daemon")
    cookie = cookie or DeviceCookie()
    # Checked outside in: the host name, the client header, then the device.
    require_device(app, service, cookie)
    _require_client_header(app)
    _require_known_host(app)
    _add_security_headers(app)
    _answer_errors_in_language(app, service)
    clients = ClientRegistry(
        service.bus, leave=partial(service.leave_thread, settings.owner_id), gone=service.unwatch_home
    )
    streams = streams or DeviceStreams()
    follows = StreamFollows()
    add_device_routes(app, service, streams, cookie)
    add_passkey_routes(app, service, cookie)
    add_sign_in_routes(app, service, cookie)
    _add_client_routes(app, service, clients, streams, follows)
    _add_session_routes(app, service, clients)
    _add_run_routes(app, service, hub, clients, streams)
    _add_run_follow_routes(app, hub, follows)
    _add_conversation_routes(app, service, clients)
    _add_pinned_skill_routes(app, service)
    _add_conversation_model_routes(app, service)
    _add_memory_routes(app, service)
    _add_handoff_routes(app, service)
    _add_handed_folder_routes(app, service)
    _add_file_routes(app, service)
    _add_channel_routes(app, service)
    _add_channel_plugin_routes(app, service)
    _add_channel_chat_routes(
        app, service, chats or ChannelChats(service, ChannelRuns(hub), service.channels_hub, service.approvals)
    )
    _add_web_search_routes(app, service)
    _add_sandbox_routes(app, service)
    _add_email_routes(app, service)
    _add_sign_in_routes(app, service)
    _add_skill_routes(app, service)
    _add_skill_import_routes(app, service)
    _add_job_routes(app, service)
    _add_mcp_routes(app, service)
    _add_alert_routes(app, service)
    _add_doctor_routes(app, service)
    _add_setup_check_route(app, service, web_ui)
    _add_security_audit_route(app, service)
    add_disk_routes(app, service)
    add_process_routes(app, service)
    add_approval_routes(app, service)
    _add_notification_routes(app, service)
    _add_home_routes(app, service)
    _add_proactive_routes(app, service)
    _add_task_routes(app, service)
    _add_subagent_routes(app, service)
    _add_repository_routes(app, service)
    _add_identity_routes(app, service)
    _add_prompt_routes(app, service)
    _add_speech_routes(app, service)
    _add_voice_call_routes(app, service, voice_calls or VoiceCalls(service, hub))
    add_page_question_routes(app, service, hub, clients)
    add_page_card_routes(app, service)
    add_settings_card_routes(app, service)
    add_work_conversation_routes(app, service, hub)
    add_plugin_notice_routes(app, service)
    add_plugin_call_routes(app, service)
    _add_log_level_routes(app, service)
    _add_dispatch_routes(app, service)
    _add_plugin_router_routes(app, service)
    _add_language_routes(app, service)
    _add_model_routes(app, service)
    _add_usage_routes(app, service)
    _add_host_route(app, shutdown)
    if startup is not None:
        _add_startup_routes(app, startup)
    if shutdown is not None:
        _add_shutdown_routes(app, shutdown, service)
        add_migration_routes(app, service, shutdown)
    if updates is not None:
        _add_update_routes(app, updates)
    if logs is not None:
        _add_log_routes(app, logs, streams, follows)
    add_web_ui(app, web_ui)
    return app


def _require_client_header(app: FastAPI) -> None:
    """Rejects requests without the client header. A web page can't add a custom header to a
    request to another origin without CORS approval, which the daemon never gives, so a site open
    in your browser can't send commands to 127.0.0.1. Not authentication, which is daemon/auth.py."""

    @app.middleware("http")
    async def check(request: Request, call_next):
        # An export's download is a link the browser follows itself, so it can save it to disk as it comes; it works
        # once, with a token only the app that asked for it got (daemon/migration.py).
        download = request.method == "GET" and request.url.path.startswith(EXPORTS)
        exempt = request.url.path == "/health" or is_web_ui(request.url.path) or download
        if not exempt and not request.headers.get(CLIENT_HEADER):
            return JSONResponse({"detail": f"Missing {CLIENT_HEADER} header"}, status_code=403)
        return await call_next(request)


def _answer_errors_in_language(app: FastAPI, service: AssistantService) -> None:
    """An error's detail written with `said` (core/i18n) goes in the language of the app that asked."""
    app.state.service = service

    @app.exception_handler(HTTPException)
    async def in_language(request: Request, error: HTTPException) -> Response:
        if isinstance(error.detail, Said):
            error.detail = (await _answering(request)).shown(error.detail)
        return await http_exception_handler(request, error)


async def _answering(request: Request) -> Texts:
    """The core's text in the language of the app that asked (`LANGUAGE_HEADER`): a route whose answer has text
    written with `said` in it (a skill's problems, a provider's fields) returns `texts.within(answer)`."""
    service: AssistantService = request.app.state.service
    return await service.texts(request.headers.get(LANGUAGE_HEADER))


_Answering = Annotated[Texts, Depends(_answering)]


def _require_known_host(app: FastAPI) -> None:
    """Rejects network requests that name a host other than localhost or the HTTPS listener's names. A site that
    points its domain at the daemon's address is same-origin with it, so the client header alone
    wouldn't stop its pages. The Unix socket has no browser behind it."""
    known = _LOCAL_HOSTS | set(settings.https_hosts)

    @app.middleware("http")
    async def check(request: Request, call_next):
        if not is_trusted(request) and request.url.hostname not in known:
            return JSONResponse({"detail": "Unknown host"}, status_code=403)
        return await call_next(request)


def _add_security_headers(app: FastAPI) -> None:
    """Browsers that reached the daemon over HTTPS never try plain HTTP for it again, and no other
    site may show the web UI in a frame (its own policy is a <meta> tag, which can't say that)."""

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if is_web_ui(request.url.path):
            response.headers["Content-Security-Policy"] = f"frame-ancestors {frame_ancestors(request.url.path)}"
        return response


def _add_client_routes(
    app: FastAPI, service: AssistantService, clients: ClientRegistry, streams: DeviceStreams, follows: StreamFollows
) -> None:
    @app.get("/events", response_class=EventSourceResponse, responses=_EVENT_STREAM)
    async def events(request: Request, after: int | None = None) -> EventSourceResponse:
        """Everything that changes while no run is open: memory, skills, jobs, integrations, runs
        started from other channels. Clients keep this open for their whole session, so it also
        tells which clients are connected. A new connection starts from now; a reconnection sends
        the last id it received and gets what it missed. The runs the client follows
        (`PUT /events/runs/<id>`) come down it too."""
        start = resume_point(service.bus.last_id, request.headers.get("last-event-id"), after)
        events = follows.events(
            _stream_key(request), _bus_events(service, start, clients, _client(request), request.headers)
        )
        return EventSourceResponse(streams.guard(events, device_of(request)), ping=15)

    @app.get("/clients")
    async def connected_clients() -> list[ConnectedClient]:
        return clients.list()


def _add_run_follow_routes(app: FastAPI, hub: RunHub, follows: StreamFollows) -> None:
    @app.put("/events/runs/{follow_id}")
    async def follow_run(follow_id: str, body: FollowRun, request: Request) -> Ok:
        """Sends a run's events after `after` down this client's /events stream (`run_events`, then `run_end`), so a
        browser follows every run on the one connection (daemon/follows.py). Asked again under the same id, as
        after the stream reconnected, it starts again from `after`."""
        _require_stream(request)
        run = hub.get(body.run_id)
        if run is None:
            raise HTTPException(404, said("Unknown or expired run"))
        follows.follow(_stream_key(request), follow_id, run_source(hub, follow_id, run, body.after))
        return Ok()

    @app.delete("/events/runs/{follow_id}")
    async def unfollow_run(follow_id: str, request: Request) -> Ok:
        follows.stop(_stream_key(request), follow_id)
        return Ok()


def _add_session_routes(app: FastAPI, service: AssistantService, clients: ClientRegistry) -> None:
    @app.get("/health")
    async def health() -> Ok:
        return Ok()

    @app.post("/threads/inbox")
    async def inbox_thread(request: Request) -> ThreadCreated:
        """Moves the calling client to the inbox, which routes each message to its conversation, leaving the
        one it was on."""
        thread_id = await service.inbox_thread(settings.owner_id)
        clients.on_thread(_client_id(request), thread_id)
        return ThreadCreated(thread_id=thread_id)

    @app.post("/threads")
    async def new_thread(request: Request, body: NewThread | None = None) -> ThreadCreated:
        """A new conversation for the calling client, which leaves the one it was on; an anonymous one when asked,
        which can't be changed later."""
        anonymous = body is not None and body.anonymous
        new = service.new_anonymous_thread if anonymous else service.new_thread
        thread_id = await new(settings.owner_id)
        clients.on_thread(_client_id(request), thread_id)
        return ThreadCreated(thread_id=thread_id)

    @app.post("/threads/leave")
    async def leave_thread(request: Request) -> Ok:
        """The calling client closes its conversation without moving to another, as a closed chat tab. An anonymous
        one no other client is on is deleted."""
        closed = clients.off_thread(_client_id(request))
        if closed is not None:
            await service.close_anonymous(settings.owner_id, closed)
        return Ok()

    @app.get("/memory")
    async def memory() -> MemorySnapshot:
        return await service.memory_snapshot(settings.owner_id)

    @app.put("/memory/profile/{section}")
    async def set_profile_section(section: Section, body: ProfileItems) -> MemorySnapshot:
        """Replaces one profile section with the user's own list. 422: an unknown section or too many items."""
        return await service.set_profile_section(settings.owner_id, section, body.items)

    @app.put("/memory/profile-order")
    async def set_profile_order(body: ProfileOrder) -> MemorySnapshot:
        """The order the apps show the profile's sections in; ones it leaves out come after. 422: an unknown
        section."""
        return await service.set_profile_order(settings.owner_id, body.sections)


def _add_run_routes(
    app: FastAPI, service: AssistantService, hub: RunHub, clients: ClientRegistry, streams: DeviceStreams
) -> None:
    @app.post("/threads/{thread_id}/messages")
    async def send(
        thread_id: str,
        request: Request,
        channel: Annotated[str, Form()],
        text: Annotated[str, Form()] = "",
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> RunStarted:
        attachments = await attachments_of(files)
        session = _app_session(request, channel, thread_id)
        client_id = _client_id(request)
        clients.on_thread(client_id, thread_id)
        run = hub.start(thread_id, service.send(session, text, attachments), channel, client_id, text)
        return RunStarted(run_id=run.id)

    @app.post("/threads/{thread_id}/dispatched/{dispatch_id}")
    async def send_dispatched(thread_id: str, dispatch_id: str, request: Request, body: Dispatching) -> RunStarted:
        """Sends a message the inbox sent on (a Dispatched event) here, as it was written."""
        session = _app_session(request, body.channel, thread_id)
        client_id = _client_id(request)
        clients.on_thread(client_id, thread_id)
        events = service.send_dispatched(session, dispatch_id)
        run = hub.start(thread_id, events, body.channel, client_id, body.text, brief=body.brief, carried=body.carried)
        return RunStarted(run_id=run.id)

    @app.post("/threads/{thread_id}/moves")
    async def move_dispatched(thread_id: str, request: Request, body: Moving) -> RunStarted:
        """Asks in the inbox where a message it sent on goes instead, and sends it on again (a Dispatched
        event)."""
        session = _app_session(request, body.channel, thread_id)
        events = service.move_dispatched(session, body.id or None)
        run = hub.start(thread_id, events, body.channel, _client_id(request))
        return RunStarted(run_id=run.id)

    @app.post("/routes")
    async def route_first_message(
        text: Annotated[str, Form()] = "", files: Annotated[list[UploadFile] | None, File()] = None
    ) -> Routed:
        """Where the first message of a conversation opened for no topic goes: on in the conversation it's about,
        or in the new one, by its text and what its voice recordings say. Nothing is sent; the client sends it
        there."""
        attachments = await attachments_of(files)
        return Routed(thread_id=await service.route_first_message(settings.owner_id, text, attachments))

    @app.post("/threads/{thread_id}/approvals")
    async def approve(thread_id: str, body: Approvals, request: Request) -> RunStarted:
        session = _app_session(request, body.channel, thread_id)
        run = hub.start(thread_id, service.resume(session, body.decisions), body.channel, _client_id(request))
        return RunStarted(run_id=run.id)

    @app.post("/threads/{thread_id}/cancel")
    async def cancel(thread_id: str) -> CancelResult:
        return CancelResult(cancelled=await service.cancel(thread_id))

    @app.get("/runs")
    async def runs_in_progress() -> list[RunInProgress]:
        """Replies in progress in any conversation, oldest first. `run` and `run_finished` events tell
        when this changes."""
        return [RunInProgress.of(r) for r in hub.running()]

    @app.get("/conversations/{thread_id}/live")
    async def live_conversation(thread_id: str) -> ShownConversation:
        """Its messages up to its runs in progress, and those runs, oldest first, which a client follows from
        their start (`/runs/<id>/events`) to show them as if it had been watching. After the messages, what the user
        sent there while an update installed, which runs once lo9i is back on it, each marked (`held`) with the id
        its run is announced with."""
        # Listed before the messages are read, with no wait between: a run listed here that ends while they're read
        # still stops them where it started. A run kept while an update installed that starts meanwhile is listed
        # with its `held` id, so a client shows its message once.
        runs = [RunInProgress.of(r) for r in hub.running(thread_id)]
        messages = await service.messages_before_run(thread_id)
        waiting = await service.held_messages(settings.owner_id, thread_id)
        return ShownConversation(messages=[*messages, *waiting], runs=runs)

    @app.get("/runs/{run_id}/events", response_class=EventSourceResponse, responses=_EVENT_STREAM)
    async def run_events(run_id: str, request: Request, after: int = 0) -> EventSourceResponse:
        run = hub.get(run_id)
        if run is None:
            raise HTTPException(404, said("Unknown or expired run"))
        start = int(request.headers.get("last-event-id") or after)
        return EventSourceResponse(streams.guard(_sse(hub.follow(run, start)), device_of(request)))


def _add_conversation_routes(app: FastAPI, service: AssistantService, clients: ClientRegistry) -> None:
    @app.get("/conversations")
    async def conversation_list(
        q: str = "", chats: bool = False, offset: _Offset = 0, limit: _PageLimit = None
    ) -> list[Conversation]:
        """Newest activity first: those whose title holds `q` or whose messages hold its words, from `offset`, at most
        `limit` (all without it). `chats` leaves out the inbox and those asked from a plugin's page."""
        return await service.conversations_page(settings.owner_id, q, offset, limit, chats=chats)

    # Before /conversations/{thread_id}, which would take "containing" as an id.
    @app.get("/conversations/containing")
    async def conversations_containing(q: str) -> ConversationsContaining:
        """The ids of the conversations whose messages hold every word of `q`, each as the start of a word, in no
        order: what a search box adds to the titles it matches."""
        return ConversationsContaining(thread_ids=await service.conversations_containing(settings.owner_id, q))

    @app.get("/conversations/{thread_id}")
    async def conversation(thread_id: str) -> Conversation:
        """One conversation as the list shows it: its title, tags and channels. 404: it isn't listed (a new one
        before its first message); `conversations` events tell when it changes."""
        try:
            return await service.conversation(settings.owner_id, thread_id)
        except ConversationError as e:
            raise HTTPException(404, message(e)) from e

    @app.get("/conversations/{thread_id}/messages")
    async def conversation_messages(thread_id: str) -> list[ShownMessage]:
        """Its messages, then what the user sent there while an update installed, each marked (`held`), as
        `/live` lists them."""
        messages = await service.conversation_messages(thread_id)
        return [*messages, *await service.held_messages(settings.owner_id, thread_id)]

    @app.get("/conversations/{thread_id}/tool-calls/{call_id}")
    async def conversation_tool_call(thread_id: str, call_id: str) -> ShownCall:
        """A tool call in full: its messages show each call's arguments on one line and the start of its output,
        `partial` when that leaves something out. 404: the conversation has no such call."""
        try:
            return await service.conversation_tool_call(thread_id, call_id)
        except ConversationError as e:
            raise HTTPException(404, message(e)) from e

    @app.get("/conversations/{thread_id}/tool-calls/{call_id}/steps/{index}")
    async def conversation_tool_call_step(thread_id: str, call_id: str, index: int) -> ShownCall:
        """A step inside a tool call in full (a delegate call's subagent's, a task's, a handed-off agent's own
        subagent's), by its place from 0: the call shows each step's start, `partial` when that leaves something
        out. 404: the call has no such step."""
        try:
            return await service.conversation_tool_call_step(thread_id, call_id, index)
        except ConversationError as e:
            raise HTTPException(404, message(e)) from e

    @app.get("/conversations/{thread_id}/messages/{message_id}/received")
    async def received_message(thread_id: str, message_id: str) -> ReceivedMessage:
        """A user message as the model received it, in its parts: its turn header, what the user wrote, the notes lo9i
        added, data from outside with its source, its files, and the whole text. 404: no such message there."""
        try:
            return await service.received_message(thread_id, message_id)
        except ConversationError as e:
            raise HTTPException(404, message(e)) from e

    @app.get("/conversations/{thread_id}/context")
    async def conversation_context(thread_id: str, texts: _Answering) -> ConversationContext:
        """What applies to the whole conversation on its next run: its system prompt section by section (`current`
        false when it was built before something in it changed: the model gets `system_prompt` until its next
        epoch), the plugins whose tools it loaded and its pinned skills."""
        return await service.conversation_context(settings.owner_id, thread_id, texts)

    @app.get("/conversations/{thread_id}/stats")
    async def conversation_stats(thread_id: str) -> ConversationStats:
        """Its messages, tokens and tool calls, and when it started and was last written in. All zero for a
        new one; `run_finished` events tell when they may have changed."""
        return await service.conversation_stats(settings.owner_id, thread_id)

    @app.get("/conversations/{thread_id}/approvals")
    async def pending_approvals(thread_id: str) -> list[ApprovalRequired]:
        """What its run stopped to ask and still waits for, whoever started it, so a client opening it
        can ask the user. Answered with POST /threads/<id>/approvals; empty when nothing waits."""
        return await service.pending_approvals(thread_id)

    @app.post("/conversations/{thread_id}/resume")
    async def resume_conversation(thread_id: str, request: Request) -> Ok:
        """Moves the calling client to an earlier conversation, leaving the one it was on."""
        try:
            await service.require_conversation(settings.owner_id, thread_id)
        except ConversationError as e:
            raise HTTPException(404, message(e)) from e
        clients.on_thread(_client_id(request), thread_id)
        return Ok()

    @app.post("/conversations/{thread_id}/close")
    async def close_conversation(thread_id: str) -> Ok:
        """An app took the conversation off the ones it has open, which it isn't on any more. An anonymous one no
        other client is on is deleted; any other stays."""
        if not clients.on(thread_id):
            await service.close_anonymous(settings.owner_id, thread_id)
        return Ok()

    @app.delete("/conversations/{thread_id}")
    async def delete_conversation(thread_id: str, request: Request) -> Ok:
        """Deletes a conversation no client is on. 404: no such conversation; 409: a client is on
        it or a reply is running. An anonymous one is deleted all the same."""
        if not is_anonymous(thread_id):
            _refuse_if_open(clients, thread_id, _client_id(request))
        try:
            await service.delete_conversation(settings.owner_id, thread_id)
        except ConversationBusyError as e:
            raise HTTPException(409, message(e)) from e
        except ConversationError as e:
            raise HTTPException(404, message(e)) from e
        return Ok()


def _add_handoff_routes(app: FastAPI, service: AssistantService) -> None:
    """Conversations handed to a plugin's agent (core/conversation/handoffs.py)."""

    @app.get("/agents")
    async def agents() -> list[Agent]:
        """The agents installed plugins bring, with the command the apps offer for each."""
        return await service.agents()

    @app.get("/agents/folders")
    async def agent_folders() -> AgentFolders:
        """The folders the apps offer to hand a conversation to: the workspace and the ones used before."""
        return await service.agent_folders(settings.owner_id)

    @app.get("/agents/folders/children")
    async def child_folders(path: str, hidden: bool = False) -> FolderListing:
        """The folders inside `path`, to browse to one; hidden ones (named with a dot) too when `hidden`. 400: not
        a full path, or it can't be read."""
        try:
            return await service.child_folders(path, hidden)
        except FolderError as e:
            raise HTTPException(400, message(e)) from e

    @app.get("/conversations/{thread_id}/agent")
    async def conversation_agent(thread_id: str) -> ConversationAgent:
        return ConversationAgent(handoff=await service.conversation_agent(settings.owner_id, thread_id))

    @app.put("/conversations/{thread_id}/agent")
    async def hand_conversation(thread_id: str, body: HandTo) -> ConversationAgent:
        """400: no plugin brings that agent, or the folder doesn't exist."""
        try:
            handoff = await service.hand_conversation(settings.owner_id, thread_id, body.command, body.folder)
        except HandoffError as e:
            raise HTTPException(400, message(e)) from e
        return ConversationAgent(handoff=handoff)

    @app.delete("/conversations/{thread_id}/agent")
    async def take_back_conversation(thread_id: str) -> ConversationAgent:
        await service.take_back_conversation(settings.owner_id, thread_id)
        return ConversationAgent()

    @app.post("/conversations/{thread_id}/agent/messages")
    async def message_agent(
        thread_id: str,
        text: Annotated[str, Form()] = "",
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> Ok:
        """Passes a message, and the files sent with it, on to the agent while it works on the conversation's
        last one; it takes it between its steps. 400: neither text nor files. 409: it isn't working, or can't
        take messages while it works."""
        if not text.strip() and not files:
            raise HTTPException(400, said("Write a message or attach a file."))
        attachments = await attachments_of(files)
        try:
            await service.message_agent(settings.owner_id, thread_id, text, attachments)
        except HandoffError as e:
            raise HTTPException(409, message(e)) from e
        return Ok()

    @app.put("/conversations/{thread_id}/agent/messages/{message_id}")
    async def edit_agent_message(thread_id: str, message_id: str, body: AgentMessageEdit, request: Request) -> Ok:
        """Sends `text` instead of a message the agent hasn't got to yet, with its files. 400: no text. 409: it took the
        message already, isn't working, or can't take messages back."""
        if not body.text.strip():
            raise HTTPException(400, said("Write a message."))
        channel = request.headers.get(CLIENT_HEADER, "")
        try:
            await service.edit_agent_message(settings.owner_id, thread_id, channel, message_id, body.text)
        except HandoffError as e:
            raise HTTPException(409, message(e)) from e
        return Ok()

    @app.delete("/conversations/{thread_id}/agent/messages/{message_id}")
    async def withdraw_agent_message(thread_id: str, message_id: str) -> Ok:
        """Takes back a message the agent hasn't got to yet. 409 as for editing it."""
        try:
            await service.withdraw_agent_message(settings.owner_id, thread_id, message_id)
        except HandoffError as e:
            raise HTTPException(409, message(e)) from e
        return Ok()

    @app.post("/conversations/{thread_id}/agent/interrupt")
    async def interrupt_agent(thread_id: str) -> Ok:
        """Stops the agent's step in progress; it waits for the next message. 409 as for messages."""
        try:
            await service.interrupt_agent(settings.owner_id, thread_id)
        except HandoffError as e:
            raise HTTPException(409, message(e)) from e
        return Ok()


def _add_memory_routes(app: FastAPI, service: AssistantService) -> None:
    """Saved facts and summaries of past conversations, edited and deleted from the apps, a fact marked basic or not.
    404: it's gone; 400: empty text."""

    @app.get("/memory/about-you")
    async def about_you() -> AboutYouStatus:
        """The About you step's answers as the profile holds them; `needed` while it has no name, when the apps
        show the step on their own."""
        return await service.about_you(settings.owner_id)

    @app.put("/memory/about-you")
    async def save_about_you(body: AboutYouAnswers, texts: _Answering) -> AboutYouSaved:
        """Writes the answers to the profile at once (a `memory` event). 400: no name."""
        found = await _memory_call(service.save_about_you(settings.owner_id, body.answers()))
        shown = [replace(s, servers=[server_install.in_language(v, texts.language) for v in s.servers]) for s in found]
        return texts.within(AboutYouSaved(shown))

    @app.get("/memory/facts")
    async def saved_facts() -> list[Fact]:
        return await service.saved_facts(settings.owner_id)

    @app.put("/memory/facts/{fact_id}")
    async def edit_fact(fact_id: str, body: MemoryText) -> Fact:
        return await _memory_call(service.edit_fact(settings.owner_id, fact_id, body.text))

    @app.put("/memory/facts/{fact_id}/basic")
    async def set_fact_basic(fact_id: str, body: FactBasic) -> Fact:
        """A basic fact is in every conversation's system prompt (from its next epoch); the others come into a turn
        when a message touches them. Its id stays. 400: too long to be basic."""
        return await _memory_call(service.set_fact_basic(settings.owner_id, fact_id, body.basic))

    @app.delete("/memory/facts/{fact_id}")
    async def delete_fact(fact_id: str) -> Ok:
        await _memory_call(service.delete_fact(settings.owner_id, fact_id))
        return Ok()

    @app.get("/memory/episodes")
    async def saved_episodes() -> list[Episode]:
        return await service.saved_episodes(settings.owner_id)

    @app.put("/memory/episodes/{episode_id}")
    async def edit_episode(episode_id: str, body: MemoryText) -> Episode:
        return await _memory_call(service.edit_episode(settings.owner_id, episode_id, body.text))

    @app.delete("/memory/episodes/{episode_id}")
    async def delete_episode(episode_id: str) -> Ok:
        await _memory_call(service.delete_episode(settings.owner_id, episode_id))
        return Ok()


async def _memory_call[T](call: Awaitable[T]) -> T:
    try:
        return await call
    except MemoryNotFoundError as e:
        raise HTTPException(404, message(e)) from e
    except MemoryEditError as e:
        raise HTTPException(400, message(e)) from e


def _add_pinned_skill_routes(app: FastAPI, service: AssistantService) -> None:
    """Skills pinned to a conversation: in full in its system prompt from the next user message on."""

    @app.get("/conversations/{thread_id}/pinned")
    async def pinned_skills(thread_id: str) -> PinnedSkills:
        return PinnedSkills(skills=await service.pinned_skills(settings.owner_id, thread_id))

    @app.put("/conversations/{thread_id}/pinned/{name}")
    async def pin_skill(thread_id: str, name: str) -> PinnedSkills:
        """404: no such skill."""
        try:
            return PinnedSkills(skills=await service.pin_skill(settings.owner_id, thread_id, name))
        except SkillError as e:
            raise HTTPException(404, message(e)) from e

    @app.delete("/conversations/{thread_id}/pinned/{name}")
    async def unpin_skill(thread_id: str, name: str) -> PinnedSkills:
        return PinnedSkills(skills=await service.unpin_skill(settings.owner_id, thread_id, name))


def _add_conversation_model_routes(app: FastAPI, service: AssistantService) -> None:
    """The model a conversation answers with instead of the main one (core/conversation/own_model.py)."""

    @app.get("/models")
    async def conversation_models() -> ConversationModels:
        """The models a conversation can answer with. 400: the provider couldn't say which."""
        try:
            models = await service.conversation_models()
        except ModelChangeError as e:
            raise HTTPException(400, message(e)) from e
        return ConversationModels(main=(await service.model_status()).model, models=models)

    @app.get("/conversations/{thread_id}/model")
    async def conversation_model(thread_id: str) -> ConversationModel:
        return await service.conversation_model(settings.owner_id, thread_id)

    @app.put("/conversations/{thread_id}/model")
    async def set_conversation_model(thread_id: str, body: ModelPick) -> ConversationModel:
        """From the next message on. 400: not a model it can answer with. 409: a reply runs there or waits for an
        answer."""
        try:
            return await service.set_conversation_model(settings.owner_id, thread_id, body.model)
        except ModelChangeError as e:
            raise HTTPException(400, message(e)) from e
        except ConversationBusyError as e:
            raise HTTPException(409, message(e)) from e

    @app.get("/conversations/{thread_id}/background-work")
    async def background_work(thread_id: str) -> list[BackgroundItem]:
        """Everything the conversation started that goes on in the background (subagents, coding tasks, plugins'
        work, scheduled checks) and how the latest ended: those running first. `subagents`, `tasks_beside`,
        `agent_task_step`, `background_work` and `follow_up_checks` events say it may have changed."""
        return await service.background_work(settings.owner_id, thread_id)

    @app.get("/conversations/{thread_id}/follow-ups")
    async def follow_up_checks(thread_id: str) -> list[Check]:
        """The checks the assistant scheduled for itself there, still to run, soonest first. `follow_up_checks`
        events tell when they change."""
        return await service.follow_up_checks(settings.owner_id, thread_id)

    @app.delete("/conversations/{thread_id}/follow-ups/{check_id}")
    async def cancel_follow_up_check(thread_id: str, check_id: str) -> Ok:
        """404: it isn't scheduled (it ran already, or was cancelled)."""
        if not await service.cancel_follow_up_check(settings.owner_id, thread_id, check_id):
            raise HTTPException(404, said("That check isn't scheduled any more."))
        return Ok()

    @app.post("/conversations/{thread_id}/read")
    async def read_conversation(thread_id: str) -> Ok:
        """The user saw it: it's no longer unread."""
        await service.mark_read(settings.owner_id, thread_id)
        return Ok()


def _refuse_if_open(clients: ClientRegistry, thread_id: str, caller: str) -> None:
    on_it = clients.on(thread_id)
    if caller in on_it:
        raise HTTPException(409, said("You're on this conversation. Start a new one first, then delete it."))
    if on_it:
        raise HTTPException(
            409, said("It's open in another window or app. Move that one to another conversation first.")
        )


# A page of a list the apps load as it's scrolled (Files, Notifications, Conversations). Without one, the whole list, as
# the terminal app reads it.
_PageLimit = Annotated[int | None, Query(ge=1, le=200)]
_Offset = Annotated[int, Query(ge=0)]


def _add_handed_folder_routes(app: FastAPI, service: AssistantService) -> None:
    """The folders the apps' folder panel shows (core/handed_folder/): the one a conversation is handed to, the home
    folder beside one that isn't, and any folder of the user's that a plugin's page opens (`folder`, its full path)."""

    async def handed(thread_id: str) -> PanelFolder:
        return await _handed_folder(service.handed_folder(settings.owner_id, thread_id))

    async def home() -> PanelFolder:
        return await _handed_folder(service.home_folder())

    async def owned(folder: str) -> PanelFolder:
        return await _handed_folder(service.owned_folder(folder))

    for base, shown in (
        ("/conversations/{thread_id}/agent/folder", handed),
        ("/folders/home", home),
        ("/folders/at", owned),
    ):
        _add_panel_folder_routes(app, service, base, shown)
    for base, shown in (("/conversations/{thread_id}/agent/folder", handed), ("/folders/at", owned)):
        _add_folder_change_routes(app, base, shown)

    @app.get("/settings/folder-deleting")
    async def folder_deleting() -> FolderDeleting:
        """Whether the panel may delete files; off until the user turns it on."""
        return FolderDeleting(enabled=await service.folder_deleting())

    @app.put("/settings/folder-deleting")
    async def set_folder_deleting(body: FolderDeleting) -> FolderDeleting:
        return FolderDeleting(enabled=await service.set_folder_deleting(body.enabled))


def _add_panel_folder_routes(
    app: FastAPI, service: AssistantService, base: str, shown: Callable[..., Awaitable[PanelFolder]]
) -> None:
    """What the panel reads and does in the folder `shown` finds, at `base`. Paths are relative to it; what changes
    there is what the user does from the panel: saving a file they edited, deleting one (to the trash), pasting.
    400: a path outside it, or one the panel doesn't show (.git, node_modules, .venv, what git ignores). 403: deleting
    while it's turned off in Settings. 404: the conversation isn't with an agent, or the path isn't there. 409: saving a
    file that changed since it was read."""

    @app.get(base)
    async def folder_contents(
        folder: Annotated[PanelFolder, Depends(shown)], path: str = "", hidden: bool = False
    ) -> FolderContents:
        """The files and folders in `path`, "" for the folder itself: folders first, then files, by name, those git
        says were deleted there marked `deleted` (not in the home folder). A folder deleted with everything in it lists
        those files. Hidden ones (named with a dot) only when `hidden`."""
        return await _handed_folder(folder.contents(path, hidden))

    @app.get(f"{base}/file")
    async def folder_file(folder: Annotated[PanelFolder, Depends(shown)], path: str) -> FilePreview:
        """A file's text, its start for a big one; none for a file that isn't text. `version` is what it was read as,
        to save it with."""
        return await _handed_folder(folder.file(path))

    @app.put(f"{base}/file")
    async def save_folder_file(folder: Annotated[PanelFolder, Depends(shown)], path: str, body: FileEdit) -> SavedFile:
        """Saves a file read as `version`, whole; 409, with nothing saved, when it changed since."""
        return await _handed_folder(folder.save(path, body.text, body.version))

    @app.delete(f"{base}/file")
    async def delete_folder_file(folder: Annotated[PanelFolder, Depends(shown)], path: str) -> Ok:
        """Moves a file the panel shows to the system's trash, when the user asks from it; never a folder (404, as a
        path not there)."""
        await _handed_folder(service.delete_shown_file(folder, path))
        return Ok()

    @app.post(f"{base}/clipboard")
    async def copy_folder_file(folder: Annotated[PanelFolder, Depends(shown)], path: str) -> Ok:
        """Puts a file or folder the panel shows ("" for the folder itself) on the Mac's clipboard, as Finder's Copy
        does, so Paste in Finder copies it. 503 when it can't (not a Mac, nobody logged in to take it)."""
        await _handed_folder(folder.copy(path))
        return Ok()

    @app.post(f"{base}/paste")
    async def paste_into_folder(folder: Annotated[PanelFolder, Depends(shown)], path: str = "") -> Pasted:
        """Copies the files and folders on the Mac's clipboard (copied by Finder or the panel) into the folder at
        `path` ("" for the folder itself), or the one holding the file there, as Finder's Paste does: a name taken
        gets " copy". `paths` lists them as the panel names them; none when the clipboard held no files. 503 when it
        can't be read (not a Mac, nobody logged in)."""
        return await _handed_folder(folder.paste(path))


def _add_folder_change_routes(app: FastAPI, base: str, shown: Callable[..., Awaitable[PanelFolder]]) -> None:
    """What git says changed in the folder `shown` finds, at `base`; the errors as _add_panel_folder_routes'."""

    @app.get(f"{base}/diff")
    async def folder_diff(folder: Annotated[PanelFolder, Depends(shown)], path: str) -> FileDiff:
        """What changed in a file git lists as changed, as `git diff` against the last commit shows it (a new file
        whole, as added); its start for a big one. 404 for a path git doesn't list as a changed file."""
        return await _handed_folder(folder.diff(path))

    @app.get(f"{base}/changes")
    async def folder_changes(folder: Annotated[PanelFolder, Depends(shown)]) -> FolderChanges:
        """What git says changed in the folder; nothing outside a repository."""
        return await _handed_folder(folder.changes())

    @app.get(f"{base}/refresh")
    async def refresh_folder(
        folder: Annotated[PanelFolder, Depends(shown)],
        path: Annotated[list[str], Query()],
        texts: _Answering,
        hidden: bool = False,
    ) -> FolderRefresh:
        """Each folder in `path` (repeated, "" for the folder itself) as its listing gives it, and what git says
        changed, git asked once: the panel's refresh, with every open folder. A folder that can't be read (gone since,
        a path it doesn't show) says why in its `error` instead of failing the rest."""
        return texts.within(await _handed_folder(folder.refresh(path, hidden)))


async def _handed_folder[T](reading: Awaitable[T]) -> T:
    try:
        return await reading
    except (NotHandedError, MissingPathError) as e:
        raise HTTPException(404, message(e)) from e
    except DeletingOffError as e:
        raise HTTPException(403, message(e)) from e
    except ClipboardError as e:
        raise HTTPException(503, message(e)) from e
    except ChangedFileError as e:
        raise HTTPException(409, message(e)) from e
    except HandedFolderError as e:
        raise HTTPException(400, message(e)) from e


def _add_file_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/files")
    async def file_list(q: str = "", offset: _Offset = 0, limit: _PageLimit = None) -> list[UploadedFile]:
        """The files in the user's conversations, sent by them or brought by tool results, newest first: those
        matching `q` (name, type, where it came from or conversation), from `offset`, at most `limit` (all
        without it)."""
        return await service.files_page(settings.owner_id, q, offset, limit)

    @app.get("/conversations/{thread_id}/files")
    async def conversation_files(thread_id: str) -> list[UploadedFile]:
        """The files in one conversation, sent there or brought by its tool results, newest first."""
        return await service.conversation_files(settings.owner_id, thread_id)

    @app.get("/files/count")
    async def file_count(q: str = "") -> FileCount:
        """How many files match `q`, for the apps' page controls."""
        return FileCount(total=await service.count_files(settings.owner_id, q))

    @app.post("/files/delete")
    async def delete_files(body: FilePaths) -> DeletedFiles:
        """Deletes those of the files from disk; the messages that refer to them stay. Only paths the list has:
        others (gone already, or never one of the user's files) are left out of `deleted`."""
        return DeletedFiles(deleted=await service.delete_files(settings.owner_id, body.paths))

    @app.get("/files/content", response_class=Response, responses=_FILE)
    async def file_content(path: str) -> Response:
        """One of those files, by its path in the list, to view or save. 404: no such file."""
        try:
            file, data = await service.file_content(settings.owner_id, path)
        except FileUnavailableError as e:
            raise HTTPException(404, message(e)) from e
        disposition = f"inline; filename*=UTF-8''{quote(file.name)}"
        return Response(data, media_type=file.media_type, headers={"Content-Disposition": disposition})


def _add_web_search_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/integrations/web-search")
    async def web_search_status() -> WebSearchStatus:
        return await service.web_search_status()

    @app.put("/integrations/web-search/brave-key")
    async def set_brave_key(body: BraveKey) -> WebSearchStatus:
        try:
            return await service.set_brave_key(body.key)
        except InvalidSearchKeyError as e:
            raise HTTPException(400, message(e)) from e

    @app.delete("/integrations/web-search/brave-key")
    async def remove_brave_key() -> WebSearchStatus:
        return await service.remove_brave_key()


def _add_sandbox_routes(app: FastAPI, service: AssistantService) -> None:
    """The bash sandbox (core/sandbox/): on or off, and whether a container runtime can run it."""

    @app.get("/settings/bash-sandbox")
    async def sandbox_status(texts: _Answering) -> SandboxStatus:
        return texts.within(await service.sandbox_status())

    @app.put("/settings/bash-sandbox")
    async def set_sandbox(body: SandboxSwitch, texts: _Answering) -> SandboxStatus:
        try:
            return texts.within(await service.set_sandbox(body.enabled))
        except SandboxUnavailableError as e:
            raise HTTPException(400, message(e)) from e


def _add_voice_call_routes(app: FastAPI, service: AssistantService, calls: VoiceCalls) -> None:
    """Live voice calls from the browser (core/voice/, daemon/voice_calls.py) and the OpenAI key they use."""

    @app.get("/settings/voice-calls")
    async def voice_call_settings() -> VoiceCallSettings:
        return await service.voice_call_settings()

    @app.put("/settings/voice-calls/key")
    async def set_voice_call_key(body: VoiceCallKey) -> VoiceCallSettings:
        """400: OpenAI doesn't accept the key."""
        try:
            return await service.set_voice_call_key(body.key)
        except VoiceKeyError as e:
            raise HTTPException(400, message(e)) from e

    @app.delete("/settings/voice-calls/key")
    async def remove_voice_call_key() -> VoiceCallSettings:
        return await service.remove_voice_call_key()

    @app.put("/settings/voice-calls/voice")
    async def set_voice_call_voice(body: VoiceCallVoice) -> VoiceCallSettings:
        """Used from the next call. 400: not one of the voices."""
        try:
            return await service.set_voice_call_voice(body.voice)
        except VoiceChoiceError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/conversations/{thread_id}/voice-call")
    async def start_voice_call(thread_id: str, body: VoiceCallOffer) -> VoiceCallAnswer:
        """Starts a call in the conversation from the browser's offer. 409: no OpenAI key, the inbox, or a call on
        there already; 502: OpenAI refused the call."""
        try:
            answer = await calls.start(settings.owner_id, thread_id, body.sdp)
        except VoiceCallError as e:
            raise HTTPException(409, message(e)) from e
        except RealtimeError as e:
            raise HTTPException(502, message(e)) from e
        return VoiceCallAnswer(call_id=answer.call_id, sdp=answer.sdp)

    @app.delete("/voice-calls/{call_id}")
    async def end_voice_call(call_id: str) -> VoiceCallEnded:
        return VoiceCallEnded(ended=await calls.end(call_id))


def _add_channel_routes(app: FastAPI, service: AssistantService) -> None:
    """For the apps: the installed chat channels and their setup buttons."""

    @app.get("/channels")
    async def channels() -> list[ChannelStatus]:
        return await service.channels()

    @app.post("/channels/{name}/actions/{action}")
    async def press_channel_action(name: str, action: str, request: Request) -> Ok:
        """409: the channel isn't connected."""
        if channel_of(request) is not None:
            raise HTTPException(403, said("Only the apps press a channel's buttons."))
        try:
            service.press_channel_action(name, action)
        except ChannelNotConnectedError as e:
            raise HTTPException(409, message(e)) from e
        return Ok()


def _add_channel_plugin_routes(app: FastAPI, service: AssistantService) -> None:
    """For a channel plugin's process, with its token (docs/channel-plugins.md)."""

    @app.get("/channels/{name}/stream", response_class=EventSourceResponse, responses=_EVENT_STREAM)
    async def channel_stream(
        name: str,
        request: Request,
        edit_seconds: float = 1.0,
        draft_limit: int = 3500,
        message_limit: int = 3500,
        voice: bool = False,
    ) -> EventSourceResponse:
        """The channel's limits come with the request: how often it may edit a message, how long a
        draft and a message may be, and whether it sends voice notes."""
        _require_channel(request, name)
        limits = ChatLimits(edit_seconds, draft_limit, message_limit, voice)
        events = service.channels_hub.attach(name, limits)
        return EventSourceResponse(({"event": e.kind, "data": json.dumps(e.data)} async for e in events), ping=15)

    @app.put("/channels/{name}/status")
    async def channel_status(name: str, body: ChannelItems, request: Request) -> Ok:
        _require_channel(request, name)
        service.channels_hub.set_status(name, body.items)
        return Ok()

    @app.post("/channels/{name}/deliveries/{delivery_id}")
    async def channel_delivered(name: str, delivery_id: str, body: DeliveryResult, request: Request) -> Ok:
        _require_channel(request, name)
        service.channels_hub.confirm(delivery_id, body.error, body.message, body.messages)
        return Ok()


def _add_channel_chat_routes(app: FastAPI, service: AssistantService, chats: ChannelChats) -> None:
    """What the user does in a channel's chat (core/channels/chat/conversations.py). Each answers at once;
    what follows reaches the chat as operations on the channel's stream."""

    @app.post("/channels/{name}/messages")
    async def channel_message(
        name: str,
        request: Request,
        chat: Annotated[str, Form()],
        text: Annotated[str, Form()] = "",
        voice: Annotated[bool, Form()] = False,
        files: Annotated[list[UploadFile] | None, File()] = None,
        reply_to: Annotated[str, Form()] = "",
        message: Annotated[str, Form()] = "",
    ) -> Ok:
        """`voice`: the message was a voice note (Settings → Audio can speak only those replies). `reply_to`:
        the id of the message it replies to, whose conversation it goes on in; `message`: its own id."""
        _require_channel(request, name)
        attachments = await attachments_of(files)
        chats.spawn(chats.message(name, chat, text, attachments, voice, reply_to, message))
        return Ok()

    @app.post("/channels/{name}/presses")
    async def channel_press(name: str, body: ChannelPress, request: Request) -> Ok:
        _require_channel(request, name)
        chats.spawn(chats.press(name, body.chat, body.message, body.text, body.data))
        return Ok()

    @app.post("/channels/{name}/commands")
    async def channel_command(name: str, body: ChannelCommand, request: Request) -> CommandReply:
        _require_channel(request, name)
        return CommandReply(text=await chats.command(name, body.command, body.text, body.chat, body.reply_to))


def _require_channel(request: Request, name: str) -> None:
    """These routes are only for the channel's own process."""
    if channel_of(request) != name:
        raise HTTPException(403, f"Only the {name} channel's process uses this.")


def _add_model_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/settings/model/providers")
    async def model_providers(texts: _Answering) -> list[ModelProvider]:
        return texts.within(service.model_providers())

    @app.get("/settings/model")
    async def model_status() -> ModelStatus:
        return await service.model_status()

    @app.put("/settings/model")
    async def set_model(body: ModelChange) -> ModelStatus:
        """Checks that both models answer with these settings, then uses them."""
        try:
            return await service.set_model(body.provider, body.values, body.model, body.worker_model)
        except ModelSettingsError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/settings/model/available")
    async def available_models(body: ModelValues) -> list[ModelOption]:
        """The models the provider offers for these values, to pick from; empty when it can't list
        them. 400: the provider refused the values or can't be reached."""
        try:
            return await service.available_models(body.provider, body.values)
        except ModelSettingsError as e:
            raise HTTPException(400, message(e)) from e

    @app.delete("/settings/model")
    async def reset_model() -> ModelStatus:
        """Back to the model in .env."""
        return await service.reset_model()

    _add_backup_model_routes(app, service)


def _add_backup_model_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/settings/model/backups")
    async def backup_models() -> list[BackupModelStatus]:
        """In the order they're tried when the model fails on the provider's side."""
        return await service.backup_models()

    @app.post("/settings/model/backups")
    async def add_backup_model(body: BackupModelAdd) -> list[BackupModelStatus]:
        """Checks that it answers, then adds it last."""
        try:
            return await service.add_backup_model(body.provider, body.values, body.model)
        except ModelSettingsError as e:
            raise HTTPException(400, message(e)) from e

    @app.put("/settings/model/backups/order")
    async def order_backup_models(body: BackupModelOrder) -> list[BackupModelStatus]:
        try:
            return await service.order_backup_models(body.ids)
        except ModelSettingsError as e:
            raise HTTPException(400, message(e)) from e

    @app.delete("/settings/model/backups/{backup_id}")
    async def remove_backup_model(backup_id: str) -> list[BackupModelStatus]:
        return await service.remove_backup_model(backup_id)


def _add_speech_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/settings/speech")
    async def speech_settings() -> SpeechStatus:
        return await service.speech_settings()

    @app.put("/settings/speech")
    async def set_speech(body: SpeechChange) -> SpeechStatus:
        try:
            return await service.set_speech(body.model, body.languages, body.decoding)
        except SpeechSettingsError as e:
            raise HTTPException(400, message(e)) from e

    @app.put("/settings/speech/replies")
    async def set_spoken_replies(body: SpokenRepliesChange) -> SpeechStatus:
        try:
            return await service.set_spoken_replies(body.spoken_replies, body.voice)
        except SpeechSettingsError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/speech", response_class=Response, responses=_WAV)
    async def speak(body: SpeakRequest) -> Response:
        """The text read aloud on this host (Kokoro), as WAV."""
        try:
            return Response(await service.speak(body.text, "wav", body.voice), media_type="audio/wav")
        except SynthesisError as e:
            raise HTTPException(400, message(e)) from e


def _add_email_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/integrations/email/providers")
    async def email_providers(texts: _Answering) -> list[EmailProvider]:
        """The presets of the email plugins that are on, in the app's language where their plugin translates them."""
        return [email_presets.in_language(p, texts.language) for p in await service.email_providers()]

    @app.get("/integrations/email/accounts")
    async def email_accounts() -> list[EmailAccount]:
        """The default account first."""
        return await service.email_accounts()

    @app.post("/integrations/email/accounts")
    async def add_email_account(body: EmailSettings) -> EmailAccount:
        """Checks the logins with the servers first. The first account becomes the default."""
        return await _email(
            service.add_email_account(
                body.label,
                body.host,
                body.port,
                body.username,
                body.password,
                body.sender,
                body.imap_host,
                body.imap_port,
                body.plugin,
            )
        )

    @app.put("/integrations/email/accounts/{account_id}")
    async def update_email_account(account_id: str, body: EmailSettings) -> EmailAccount:
        return await _email(
            service.update_email_account(
                account_id,
                body.label,
                body.host,
                body.port,
                body.username,
                body.password,
                body.sender,
                body.imap_host,
                body.imap_port,
            )
        )

    @app.post("/integrations/email/oauth/start")
    async def start_email_sign_in(body: EmailSignIn) -> SignInPage:
        """The provider's sign-in page; the browser comes back to `redirect_uri`. 400: unknown
        provider, missing values, or lo9i's own app asked to send the browser back off this computer. 404: unknown
        account."""
        page = await _email(
            service.start_email_sign_in(
                body.provider,
                body.client_id,
                body.client_secret,
                body.redirect_uri,
                body.address,
                body.label,
                body.account_id,
                body.plugin,
            )
        )
        return SignInPage(url=page)

    @app.put("/integrations/email/accounts/{account_id}/label")
    async def rename_email_account(account_id: str, body: EmailAccountName) -> EmailAccount:
        """Only the name; the sign-in stays."""
        return await _email(service.rename_email_account(account_id, body.label))

    @app.put("/integrations/email/accounts/{account_id}/default")
    async def default_email_account(account_id: str) -> EmailAccount:
        return await _email(service.set_default_email_account(account_id))

    @app.put("/integrations/email/accounts/{account_id}/alerts")
    async def new_mail_alerts(account_id: str, body: NewMailAlerts) -> EmailAccount:
        return await _email(service.set_new_mail_alerts(account_id, body.channel))

    @app.get("/integrations/email/recipients")
    async def email_recipients() -> EmailRecipients:
        """Who the agent may email without asking, from any account, besides the user's own accounts."""
        return EmailRecipients(addresses=await service.email_recipients())

    @app.put("/integrations/email/recipients")
    async def set_email_recipients(body: EmailRecipients) -> EmailRecipients:
        return EmailRecipients(addresses=await service.set_email_recipients(body.addresses))

    @app.delete("/integrations/email/accounts/{account_id}")
    async def remove_email_account(account_id: str) -> Ok:
        await _email(service.remove_email_account(account_id))
        return Ok()


async def _email[T](call: Awaitable[T]) -> T:
    """404 for an unknown account, 400 for anything else that went wrong."""
    try:
        return await call
    except EmailAccountNotFoundError as e:
        raise HTTPException(404, message(e)) from e
    except EmailError as e:
        raise HTTPException(400, message(e)) from e


def _add_sign_in_routes(app: FastAPI, service: AssistantService) -> None:
    @app.post("/oauth/finish")
    async def finish_sign_in(body: SignInCode) -> SignedIn:
        """The last step of a sign-in (an email account, a remote MCP server, a plugin). Open to unpaired
        browsers: the one-time state is the proof (the web app's /app/oauth page may be opened on
        the daemon's own computer, before pairing). 400: expired state, refused code, or a server
        that won't work with the tokens."""
        try:
            return await service.finish_sign_in(body.state, body.code)
        except (SignInError, EmailError, McpServerError) as e:
            raise HTTPException(400, message(e)) from e


def _add_skill_import_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/skill-imports")
    async def importable_skills(texts: _Answering) -> Importables:
        """Claude Code's and Codex's skills on this computer, each with whether it was imported or changed since."""
        return texts.within(await service.importable_skills(settings.owner_id))

    @app.post("/skill-imports")
    async def import_skills(body: SkillImport, texts: _Answering) -> list[ImportOutcome]:
        """Import the skills the user picked; one imported before is updated. Each says how it went."""
        return texts.within(await service.import_skills(settings.owner_id, body.ids, body.replace))


def _add_skill_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/skills")
    async def skills(texts: _Answering) -> list[SkillSummary]:
        return texts.within(await service.list_skills())

    @app.get("/skills/{name}")
    async def skill(name: str, texts: _Answering) -> Skill:
        try:
            return texts.within(await service.get_skill(name))
        except SkillError as e:
            raise HTTPException(404, message(e)) from e

    @app.put("/skills/{name}")
    async def update_skill(name: str, body: SkillChange, texts: _Answering) -> Skill:
        """404: no such skill. 400: built in, or the text is empty."""
        try:
            await service.get_skill(name)
        except SkillError as e:
            raise HTTPException(404, message(e)) from e
        try:
            return texts.within(await service.update_skill(name, body.description, body.instructions))
        except SkillError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/skills/{name}/update")
    async def update_installed_skill(name: str, texts: _Answering) -> Skill:
        """Install the skill again from its repository. 404: no such skill. 400: not installed, or
        the repository can't be read."""
        try:
            await service.get_skill(name)
        except SkillError as e:
            raise HTTPException(404, message(e)) from e
        try:
            return texts.within(await service.update_installed_skill(name))
        except (SkillError, RepositoryError) as e:
            raise HTTPException(400, message(e)) from e

    @app.delete("/skills/{name}")
    async def delete_skill(name: str) -> Removed:
        """404: no such skill. 400: built in, or it comes with an MCP server."""
        try:
            await service.get_skill(name)
        except SkillError as e:
            raise HTTPException(404, message(e)) from e
        try:
            return Removed(kept=await service.delete_skill(name))
        except SkillError as e:
            raise HTTPException(400, message(e)) from e


def _add_repository_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/repositories/updates")
    async def plugin_updates() -> list[PluginUpdate]:
        """Installed plugins the extras have a newer version of, as of the last check. Empty while
        checks are off."""
        return await service.plugin_updates()

    @app.get("/settings/plugin-updates")
    async def plugin_update_checks() -> PluginUpdateChecks:
        return PluginUpdateChecks(enabled=await service.plugin_update_checks())

    @app.put("/settings/plugin-updates")
    async def set_plugin_update_checks(body: PluginUpdateChecks) -> PluginUpdateChecks:
        return PluginUpdateChecks(enabled=await service.set_plugin_update_checks(body.enabled))

    @app.get("/repositories")
    async def repositories() -> list[Repository]:
        """The repositories plugins are listed from: the official extras first, then the added ones."""
        return await service.repositories()

    @app.post("/repositories")
    async def add_repository(body: RepositoryAdd, request: Request) -> Repository:
        """400: listed already, can't be read (with the token, for a private one), or offers no plugins. 403: from a
        paired device, and the owner didn't approve it (core/mcp/owner_approval.py)."""
        try:
            return await service.add_repository(body.url, body.token, _asked_by(request))
        except NotApprovedError as e:
            raise HTTPException(403, message(e)) from e
        except RepositoryError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/repositories/remove")
    async def remove_repository(body: RepositoryUrl) -> Ok:
        """Its installed plugins stay. 400: the extras, or a repository not listed."""
        try:
            await service.remove_repository(body.url)
        except RepositoryError as e:
            raise HTTPException(400, message(e)) from e
        return Ok()

    @app.get("/plugins/keys")
    async def kept_plugin_keys() -> list[KeptKeys]:
        """Everything removed plugins left kept: each plugin's keys while it isn't installed again (`repository`
        empty), and each private repository's token nothing needs any more (`plugin` empty). `plugins` and
        `settings` events tell when it may have changed."""
        return await service.kept_keys()

    @app.post("/plugins/keys/forget")
    async def forget_plugin_keys(body: KeptKeys) -> Ok:
        """Delete what a removed plugin left kept (Removed.kept), when the user says so."""
        await service.forget_keys(body)
        return Ok()

    @app.get("/repositories/plugins")
    async def repository_plugins(texts: _Answering, cached: bool = False) -> list[RepositoryPlugins]:
        """What every listed repository offers; one that can't be read has an error instead.
        `cached=true` answers from the listings kept from the last read, reaching only a repository
        never read; a read that finds something new publishes `plugins`."""
        plugins = await service.repository_plugins(cached)
        return texts.within([listed.in_language(p, texts.language) for p in plugins])

    @app.post("/repositories/browse")
    async def browse_repository(body: RepositoryAddress, texts: _Answering) -> RepositoryContents:
        """The skills and MCP servers a git repository offers. 400: it can't be read or has none."""
        try:
            return texts.within(contents.in_language(await service.browse_repository(body.url), texts.language))
        except RepositoryError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/repositories/install")
    async def install_from_repository(
        body: RepositoryInstall, request: Request, texts: _Answering
    ) -> InstalledFromRepository:
        """400: the repository can't be read, lacks something picked, a name is taken, or a field is empty. 403: a
        paired device's install of code that runs here, which the owner didn't approve (core/mcp/owner_approval.py)."""
        wanted = [ServerValues(s.name, s.values) for s in body.servers]
        try:
            return texts.within(
                await service.install_from_repository(body.url, body.skills, wanted, _asked_by(request))
            )
        except NotApprovedError as e:
            raise HTTPException(403, message(e)) from e
        except (RepositoryError, SkillError, McpServerError) as e:
            raise HTTPException(400, message(e)) from e


def _add_mcp_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/mcp/servers")
    async def mcp_servers(texts: _Answering) -> list[McpServerStatus]:
        return texts.within(await service.mcp_servers())

    @app.get("/mcp/badges")
    async def plugin_badges(texts: _Answering) -> PluginBadges:
        """The plugins' counts beside their pages in the sidebar (core/mcp/badges.py), each labeled in the language of
        the app that asked; a `badges` event says when one may have changed."""
        return await service.plugin_badges(texts.language)

    @app.get("/mcp/servers/{name}/page-items")
    async def plugin_page_items(name: str) -> list[PageItem]:
        """What a plugin's page holds (core/mcp/page_items.py), the last used first, for the sidebar; a `page_items`
        event says when it may have changed. 404: no such server. 502: the plugin couldn't say."""
        try:
            return await service.plugin_page_items(name)
        except PageItemsError as e:
            raise HTTPException(502, message(e)) from e
        except McpServerError as e:
            raise HTTPException(404, message(e)) from e

    @app.post("/mcp/probe")
    async def probe_mcp_server(body: McpServerSettings, request: Request) -> McpProbe:
        """Connect once and list the server's tools, without saving it. A remote server may ask to
        sign in instead: it can be added, then signed in to. 403: a paired device's local command the owner didn't
        approve (core/mcp/owner_approval.py)."""
        try:
            return await service.probe_mcp_server(body.server(), _asked_by(request))
        except NotApprovedError as e:
            raise HTTPException(403, message(e)) from e
        except McpServerError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/mcp/servers")
    async def add_mcp_server(body: McpServerSettings, request: Request, texts: _Answering) -> McpServerStatus:
        """403: a paired device's local command the owner didn't approve (core/mcp/owner_approval.py)."""
        try:
            return texts.within(await service.add_mcp_server(body.server(), _asked_by(request)))
        except NotApprovedError as e:
            raise HTTPException(403, message(e)) from e
        except McpServerError as e:
            raise HTTPException(400, message(e)) from e

    @app.patch("/mcp/servers/{name}")
    async def change_mcp_server(
        name: str, body: McpServerChange, request: Request, texts: _Answering
    ) -> McpServerStatus:
        """403: a new local command from a paired device the owner didn't approve (core/mcp/owner_approval.py)."""
        changes = McpServerChanges(**body.model_dump())
        try:
            return texts.within(await service.update_mcp_server(name, changes, _asked_by(request)))
        except NotApprovedError as e:
            raise HTTPException(403, message(e)) from e
        except McpServerError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/mcp/servers/{name}/sign-in")
    async def start_mcp_sign_in(name: str, body: McpSignInStart) -> SignInPage:
        """The server's sign-in page; the browser comes back to `redirect_uri`, which finishes it
        (/oauth/finish). 404: no such server. 400: a local server, one that can't be reached or
        doesn't ask to sign in."""
        if name not in {s.name for s in await service.mcp_servers()}:
            raise HTTPException(404, said("No MCP server named {name}.", name=name))
        try:
            return SignInPage(url=await service.start_mcp_sign_in(name, body.redirect_uri))
        except McpServerError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/plugins/{name}/sign-in")
    async def start_plugin_sign_in(name: str, body: PluginSignInStart) -> SignInPage:
        """The provider's sign-in page for a plugin that signs in with the user's own OAuth app (`oauth:` in its
        server.yaml); the browser comes back to `redirect_uri`, which finishes it (/oauth/finish). 404: no such
        plugin. 400: it doesn't sign in, or no client ID."""
        if name not in {s.name for s in await service.mcp_servers()}:
            raise HTTPException(404, said("No plugin named {name}.", name=name))
        try:
            return SignInPage(
                url=await service.start_plugin_sign_in(name, body.client_id, body.client_secret, body.redirect_uri)
            )
        except McpServerError as e:
            raise HTTPException(400, message(e)) from e

    @app.get("/plugins/{name}/settings")
    async def plugin_settings(name: str) -> PluginSettings:
        """The plugin's fields with their values, a secret one only saying whether it's set. 404: no such plugin.
        400: added by hand, or its installed folder can't be read."""
        if name not in {s.name for s in await service.mcp_servers()}:
            raise HTTPException(404, said("No plugin named {name}.", name=name))
        try:
            return await service.plugin_settings(name)
        except McpServerError as e:
            raise HTTPException(400, message(e)) from e

    @app.put("/plugins/{name}/settings")
    async def change_plugin_settings(name: str, body: PluginSettingsChange) -> PluginSettings:
        """Give its fields new values; its check runs first and nothing is saved when it refuses them, and its
        processes start again with them. 404: no such plugin. 400: an unknown field, a required one left empty, or
        what its check says."""
        if name not in {s.name for s in await service.mcp_servers()}:
            raise HTTPException(404, said("No plugin named {name}.", name=name))
        try:
            return await service.change_plugin_settings(name, body.values, body.clear)
        except McpServerError as e:
            raise HTTPException(400, message(e)) from e

    @app.delete("/plugins/{name}/sign-in")
    async def sign_out_plugin(name: str, texts: _Answering) -> McpServerStatus:
        """Forget the plugin's sign-in. 404: no such plugin."""
        try:
            return texts.within(await service.sign_out_plugin(name))
        except McpServerError as e:
            raise HTTPException(404, message(e)) from e

    @app.post("/mcp/servers/{name}/update")
    async def update_mcp_server_from_repository(
        name: str, texts: _Answering, body: PluginUpdateValues | None = None
    ) -> McpServerStatus:
        """Install the server again from its repository; `values` for the fields its new version asks for. 404: no
        such server. 409: the new version needs a value not given yet (its fields are in the repository's listing).
        400: not installed from one, a field it doesn't have, or the repository can't be read."""
        if name not in {s.name for s in await service.mcp_servers()}:
            raise HTTPException(404, said("No MCP server named {name}.", name=name))
        try:
            return texts.within(await service.update_mcp_server_from_repository(name, body.values if body else None))
        except server_install.UpdateNeedsValuesError as e:
            raise HTTPException(409, message(e)) from e
        except (McpServerError, RepositoryError) as e:
            raise HTTPException(400, message(e)) from e

    @app.delete("/mcp/servers/{name}")
    async def remove_mcp_server(name: str, delete_data: bool = False) -> Removed:
        """With `delete_data`, the server's data folder goes too; otherwise it stays. Its keys stay
        until the user deletes them (`kept`, POST /plugins/keys/forget)."""
        try:
            return Removed(kept=await service.remove_mcp_server(name, delete_data))
        except McpServerError as e:
            raise HTTPException(404, message(e)) from e


def _asked_by(request: Request) -> str | None:
    """The paired device a request comes from, by name, for the owner's approval of what it runs on this computer;
    None for the owner: the Unix socket, and the browser on this computer the owner marked as theirs."""
    if is_trusted(request) or on_this_computer(request):
        return None
    device = device_of(request)
    return device.name if device else "unknown"


def _add_alert_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/alerts")
    async def alerts() -> list[Alert]:
        """MCP servers and skills that keep failing, and the health check's new or growing causes, the newest
        first."""
        return await service.alerts()

    @app.post("/alerts/{area}/{name}/dismiss")
    async def dismiss_alert(area: AlertArea, name: str) -> Ok:
        await service.dismiss_alert(area, name)
        return Ok()


def _add_doctor_routes(app: FastAPI, service: AssistantService) -> None:
    """The doctor (core/doctor/): the latest health check, checking today now, and the causes marked as known
    noise. Each change publishes `doctor`."""

    @app.get("/doctor")
    async def doctor() -> DoctorPage:
        return await service.doctor_page(settings.owner_id)

    @app.get("/doctor/context")
    async def starting_context(texts: _Answering) -> StartingContext:
        """What a new conversation's context would be made of now: the system prompt part by part and the tool
        definitions, in estimated tokens, against the model's context window."""
        return await service.starting_context(settings.owner_id, texts)

    @app.post("/doctor/check")
    async def check_health() -> DoctorPage:
        """Checks today so far in the background, unless a check runs; its report comes with a `doctor` event."""
        return await service.check_health(settings.owner_id)

    @app.put("/doctor/known/{cause_id}")
    async def mark_known(cause_id: str) -> DoctorPage:
        """The cause is noise: left out from now on. 404: the latest check didn't find it."""
        if not await service.mark_known(settings.owner_id, cause_id):
            raise HTTPException(404, said("The latest check found no cause {cause}.", cause=cause_id))
        return await service.doctor_page(settings.owner_id)

    @app.delete("/doctor/known/{cause_id}")
    async def forget_known(cause_id: str) -> DoctorPage:
        """The cause shows again from the next check. 404: it wasn't marked."""
        if not await service.forget_known(settings.owner_id, cause_id):
            raise HTTPException(404, said("No known cause {cause}.", cause=cause_id))
        return await service.doctor_page(settings.owner_id)


def _add_setup_check_route(app: FastAPI, service: AssistantService, web_ui: Path) -> None:
    @app.get("/setup-check")
    async def setup_check(texts: _Answering) -> SetupReport:
        """The setup check (core/setup_check/): each part ok, a warning or failing, with a fix. It asks the model's
        provider whether the key works, so it runs only when asked."""
        return texts.within(await service.check_setup(web_ui))


def _add_security_audit_route(app: FastAPI, service: AssistantService) -> None:
    @app.get("/security-audit")
    async def security_audit(texts: _Answering) -> SetupReport:
        """The security audit (core/security_audit/): what the daemon is exposed on, who can read its data, paired
        devices and what plugins run here, each with a fix."""
        return texts.within(await service.security_audit())


def _add_notification_routes(app: FastAPI, service: AssistantService) -> None:
    """The notifications feed (core/notifications.py): only what needs the user, the reminders they asked for."""

    @app.get("/notifications")
    async def notification_list(offset: _Offset = 0, limit: _PageLimit = None) -> list[Notification]:
        """The newest first, from `offset`, at most `limit` (all without it)."""
        return await service.notifications(settings.owner_id, offset, limit)

    @app.post("/notifications/read")
    async def read_notifications() -> Ok:
        await service.mark_notifications_read(settings.owner_id)
        return Ok()

    @app.delete("/notifications/{notification_id}")
    async def dismiss_notification(notification_id: str) -> Ok:
        """404: no such notification."""
        if not await service.dismiss_notification(settings.owner_id, notification_id):
            raise HTTPException(404, said("No notification {notification}.", notification=notification_id))
        return Ok()

    @app.delete("/notifications")
    async def clear_notifications() -> Ok:
        await service.clear_notifications(settings.owner_id)
        return Ok()


def _add_home_routes(app: FastAPI, service: AssistantService) -> None:
    """Home (core/home/): its sections with their last results; each result saved publishes `home`."""

    @app.get("/home")
    async def home() -> HomePage:
        return await service.home(settings.owner_id)

    @app.post("/home/refresh")
    async def refresh_home(body: HomeRefresh) -> HomePage:
        """Builds the sections again in the background, unless a refresh runs or, unforced, the last one is
        under ten minutes old."""
        return await service.refresh_home(settings.owner_id, body.force)

    @app.put("/home/watch")
    async def watch_home(request: Request) -> Ok:
        """The calling client shows Home: it's refreshed every half hour while it does, until DELETE or until the
        client disconnects."""
        service.watch_home(_client_id(request))
        return Ok()

    @app.delete("/home/watch")
    async def unwatch_home(request: Request) -> Ok:
        service.unwatch_home(_client_id(request))
        return Ok()

    @app.put("/home/sections")
    async def save_home_sections(body: HomeSections) -> HomePage:
        """The new and changed ones are built in the background. 400: sections that can't be saved."""
        try:
            return await service.save_home_sections(settings.owner_id, body.sections)
        except HomeSectionsError as e:
            raise HTTPException(400, message(e)) from e

    @app.delete("/home/sections")
    async def reset_home_sections() -> HomePage:
        """Back to the built-in sections."""
        return await service.reset_home_sections(settings.owner_id)

    @app.delete("/home/layout")
    async def reset_home_layout() -> HomePage:
        """The same sections, their cards back in the order and widths they come with."""
        return await service.reset_home_layout(settings.owner_id)


def _add_proactive_routes(app: FastAPI, service: AssistantService) -> None:
    """The assistant's own initiative (core/proactive/): the morning briefing, the nightly and weekly reviews and their
    settings, the open loops and the kinds of suggestion muted. Each change publishes `proactive`."""

    @app.get("/proactive")
    async def proactive() -> ProactivePage:
        return await service.proactive_page(settings.owner_id)

    @app.put("/proactive/settings")
    async def save_proactive_settings(body: ProactiveSettings) -> ProactivePage:
        return await service.save_proactive_settings(settings.owner_id, body)

    @app.post("/proactive/run/{work}")
    async def start_proactive(work: Work) -> ProactivePage:
        """Writes the briefing (and sends it) or a review now, in the background, unless it runs already."""
        return await service.start_proactive(settings.owner_id, work)

    @app.post("/proactive/loops/{loop_id}")
    async def close_loop(loop_id: str, body: LoopClosing) -> ProactivePage:
        """Done, dismissed or open again. 404: no such loop."""
        try:
            return await service.close_loop(settings.owner_id, loop_id, body.status, body.stop_suggesting)
        except LoopNotFoundError as e:
            raise HTTPException(404, message(e)) from e

    @app.post("/proactive/muted")
    async def mute_kind(body: MutedKind) -> ProactivePage:
        """Stops (or starts again) suggesting that kind of thing."""
        return await service.mute_kind(settings.owner_id, body.kind, body.muted)


def _add_task_routes(app: FastAPI, service: AssistantService) -> None:
    """Coding agents' tasks. Those a conversation started show beside it, a session per tab
    (core/agent_tasks/beside.py): a `tasks_beside` event says the sessions changed, an `agent_task_step` event brings
    each step of their tasks as it's written (`thread_id`, `session_id`, `task_id`, `step`), an `agent_task_context`
    event that one said how full its agent's context is (`thread_id`, `session_id`)."""

    @app.get("/agent-tasks/running")
    async def running_tasks() -> list[RunningTask]:
        """Coding agents' tasks still running, the newest first, with their latest steps."""
        return await service.running_tasks()

    @app.get("/agent-tasks/sessions")
    async def every_task_session() -> list[TaskSession]:
        """Every conversation's coding agents' sessions, the newest first."""
        return await service.every_task_session(settings.owner_id)

    @app.get("/agent-tasks/subagents")
    async def every_task_subagent() -> list[AgentSubagent]:
        """Every conversation's subagents its coding agents sent off themselves (Claude Code's Agent tool), the newest
        first."""
        return await service.every_task_subagent(settings.owner_id)

    @app.get("/conversations/{thread_id}/task-subagents")
    async def task_subagents(thread_id: str) -> list[AgentSubagent]:
        """The subagents the coding agents of the conversation's sessions sent off themselves, oldest first; each
        `agent_task_step` event may change them."""
        return await service.task_subagents(settings.owner_id, thread_id)

    @app.get("/conversations/{thread_id}/tasks")
    async def task_sessions(thread_id: str) -> list[TaskSession]:
        """The coding agents' sessions the conversation started, oldest first."""
        return await service.task_sessions(settings.owner_id, thread_id)

    @app.get("/conversations/{thread_id}/tasks/{session_id}")
    async def task_session(thread_id: str, session_id: str) -> TaskSessionDetails:
        """Its tasks with their steps, oldest first. 404: no such session here."""
        return await _task_session_call(service.task_session(settings.owner_id, thread_id, session_id))

    @app.post("/conversations/{thread_id}/tasks/{session_id}/messages")
    async def message_task_session(
        thread_id: str,
        session_id: str,
        text: Annotated[str, Form()] = "",
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> TaskMessageSent:
        """Writes to the session's agent, with the files sent with it (it gets where they're saved): between its steps
        while it works, else as its next task. 400: neither text nor files. 404: no such session here. 409: its next
        task can't start."""
        if not text.strip() and not files:
            raise HTTPException(400, said("Write a message or attach a file."))
        attachments = await attachments_of(files)
        call = service.message_task_session(settings.owner_id, thread_id, session_id, text.strip(), attachments)
        return TaskMessageSent(sent=await _task_session_call(call))

    @app.post("/conversations/{thread_id}/tasks/{session_id}/stop")
    async def stop_task_session(thread_id: str, session_id: str) -> TaskSession:
        """Stops its task in progress. 404: no such session here. 409: it isn't working."""
        return await _task_session_call(service.stop_task_session(settings.owner_id, thread_id, session_id))

    @app.delete("/conversations/{thread_id}/tasks/{session_id}")
    async def remove_task_session(thread_id: str, session_id: str) -> Ok:
        """Takes it off the conversation's panel. 404: no such session here. 409: it's still working."""
        await _task_session_call(service.remove_task_session(settings.owner_id, thread_id, session_id))
        return Ok()


async def _task_session_call[T](call: Awaitable[T]) -> T:
    try:
        return await call
    except SessionNotFoundError as e:
        raise HTTPException(404, message(e)) from e
    except TasksBesideError as e:
        raise HTTPException(409, message(e)) from e
    except TranscriptionError as e:
        raise HTTPException(400, message(e)) from e


def _add_subagent_routes(app: FastAPI, service: AssistantService) -> None:
    """Subagents sent off in the background (core/background_subagents/). A `subagents` event says one changed
    (`id`, `thread_id`, `status`), a `subagent_step` event brings each of its steps as it starts and finishes (`id`,
    `thread_id`, `step`)."""

    @app.get("/subagents")
    async def subagent_list(thread_id: str = "") -> list[BackgroundSubagent]:
        """The conversation's, or every one without `thread_id`, the newest first."""
        return await service.background_subagents_of(thread_id)

    @app.get("/subagents/{subagent_id}")
    async def subagent(subagent_id: str) -> SubagentDetails:
        """It and its steps, oldest first. 404: no such subagent."""
        return await _subagent_call(service.subagent_details(subagent_id))

    @app.post("/subagents/{subagent_id}/answers")
    async def answer_subagent(subagent_id: str, body: SubagentAnswer) -> SubagentAnswered:
        """Answers what it waits for, as a run's approval is answered."""
        answered = await _subagent_call(service.answer_subagent(subagent_id, body.interrupt_id, body.decision))
        return SubagentAnswered(answered=answered)

    @app.post("/subagents/{subagent_id}/stop")
    async def stop_subagent(subagent_id: str) -> BackgroundSubagent:
        """Returns once it stopped. 409: it isn't working."""
        return await _subagent_call(service.stop_subagent(subagent_id))

    @app.delete("/subagents/{subagent_id}")
    async def remove_subagent(subagent_id: str) -> Ok:
        """One that ended. 409: it's still working."""
        await _subagent_call(service.remove_subagent(subagent_id))
        return Ok()


async def _subagent_call[T](call: Awaitable[T]) -> T:
    try:
        return await call
    except SubagentNotFoundError as e:
        raise HTTPException(404, message(e)) from e
    except SubagentError as e:
        raise HTTPException(409, message(e)) from e


def _add_job_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/jobs")
    async def jobs() -> list[Job]:
        return await service.list_jobs(settings.owner_id)

    @app.patch("/jobs/{name}")
    async def change_job(name: str, body: JobChange) -> Job:
        try:
            return await service.change_job(settings.owner_id, name, body.enabled, body.title)
        except JobError as e:
            raise HTTPException(400, message(e)) from e

    @app.get("/jobs/{name}/reply")
    async def job_run_reply(name: str, at: str) -> JobRunReply:
        """The reply of the job's run that started `at`, as the notification of that run links to it."""
        try:
            return JobRunReply(text=await service.job_run_reply(settings.owner_id, name, at))
        except JobError as e:
            raise HTTPException(404, message(e)) from e

    @app.delete("/jobs/{name}")
    async def delete_job(name: str) -> Ok:
        try:
            await service.delete_job(settings.owner_id, name)
        except JobError as e:
            raise HTTPException(404, message(e)) from e
        return Ok()


def _add_identity_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/assistant")
    async def assistant() -> AssistantName:
        return AssistantName(name=await service.assistant_name())

    @app.put("/assistant")
    async def rename_assistant(body: AssistantName) -> AssistantName:
        try:
            return AssistantName(name=await service.rename_assistant(body.name))
        except InvalidNameError as e:
            raise HTTPException(400, message(e)) from e


def _add_prompt_routes(app: FastAPI, service: AssistantService) -> None:
    """The system prompt texts the user edits (core/conversation/prompt_edits.py), used from the next
    user message in each conversation."""

    @app.get("/settings/prompts")
    async def prompt_sections(texts: _Answering) -> list[PromptSection]:
        return texts.within(await service.prompt_sections())

    @app.put("/settings/prompts/{name}")
    async def save_prompt(name: str, body: PromptText) -> PromptSection:
        """404: not a prompt the user can edit. 400: an empty text, or the edit can't be written."""
        try:
            return await service.save_prompt(name, body.text)
        except UnknownPromptError as e:
            raise HTTPException(404, message(e)) from e
        except PromptEditError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/settings/prompts/{name}/kept")
    async def keep_prompt(name: str) -> PromptSection:
        """Keeps the edit as it is after the built-in text changed (`built_in_changes`), which isn't said again.
        404: not a prompt the user can edit. 400: that can't be recorded."""
        try:
            return await service.keep_prompt(name)
        except UnknownPromptError as e:
            raise HTTPException(404, message(e)) from e
        except PromptEditError as e:
            raise HTTPException(400, message(e)) from e

    @app.delete("/settings/prompts/{name}")
    async def reset_prompt(name: str) -> PromptSection:
        """Back to the built-in text. 404: not a prompt the user can edit. 400: the edit can't be deleted."""
        try:
            return await service.reset_prompt(name)
        except UnknownPromptError as e:
            raise HTTPException(404, message(e)) from e
        except PromptEditError as e:
            raise HTTPException(400, message(e)) from e


def _add_usage_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/usage")
    async def usage(days: int = 7, since: AwareDatetime | None = None) -> UsageReport:
        """Tool and skill calls of the last `days` days, or since `since` (the start of the user's day, for today,
        which the app works out in its own timezone)."""
        return await service.usage_report(days, since)

    @app.get("/usage/tokens")
    async def token_usage(days: int = 7, since: AwareDatetime | None = None) -> TokenReport:
        """Tokens and cost of the model calls, by day, model, purpose, channel, conversation, job, skill and tool,
        over the last `days` days or since `since`."""
        return await service.token_report(days, since)

    @app.get("/settings/spending-limits")
    async def spending_limits() -> SpendingStatus:
        """The limits on what model calls spend (core/usage/limits.py), and what was spent today."""
        return await service.spending()

    @app.put("/settings/spending-limits")
    async def set_spending_limits(body: SpendingLimits) -> SpendingStatus:
        """Each limit in US dollars, null for none. 400: a limit that isn't more than 0."""
        try:
            return await service.set_spending_limits(body)
        except SpendingLimitsError as e:
            raise HTTPException(400, message(e)) from e


def _add_host_route(app: FastAPI, shutdown: Any | None) -> None:
    @app.get("/system/host")
    async def host_status(texts: _Answering) -> HostStatus:
        """The computer the daemon runs on: system, versions, CPU, memory, disk, uptime and load, why the daemon
        can't be stopped from the apps now, if it can't, and what stopping it asks for first."""
        refusal = shutdown.stop_refusal() if shutdown is not None else None
        note = shutdown.stop_note() if shutdown is not None else None
        return replace(await host.status(), stop_refusal=texts.shown(refusal or ""), stop_note=texts.shown(note or ""))


def _add_startup_routes(app: FastAPI, startup: Any) -> None:
    """Start at boot (daemon/startup.py). `startup` offers status(), enable() and disable()."""

    @app.get("/system/startup")
    async def startup_status(texts: _Answering) -> StartupStatus:
        return texts.within(startup.status())

    @app.post("/system/startup")
    async def enable_startup(texts: _Answering) -> StartupStatus:
        try:
            return texts.within(await startup.enable())
        except StartupError as e:
            raise HTTPException(400, message(e)) from e

    @app.delete("/system/startup")
    async def disable_startup(texts: _Answering) -> StartupStatus:
        try:
            return texts.within(await startup.disable())
        except StartupError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/system/startup/reinstall")
    async def reinstall_startup(texts: _Answering) -> StartupStatus:
        """Installs start at boot again, bringing an out-of-date one up to date (`outdated`). A daemon it started
        restarts once no run is in progress, which can't be taken back. 400: it's off, or the password was refused."""
        try:
            return texts.within(await startup.reinstall())
        except StartupError as e:
            raise HTTPException(400, message(e)) from e


def _add_shutdown_routes(app: FastAPI, shutdown: Any, service: AssistantService) -> None:
    """Restarting or stopping the daemon once no run is in progress (daemon/shutdown.py). `shutdown` offers
    request(ending), pending(), take_back() and now(). The answer goes out before the daemon stops: stopping waits
    for requests in progress."""

    @app.post("/system/restart")
    async def restart_daemon(request: Request) -> ShutdownStatus:
        return ShutdownStatus(waiting_for_runs=shutdown.request(Ending.RESTART, _asker(request)))

    @app.post("/system/stop")
    async def stop_daemon(request: Request) -> ShutdownStatus:
        """409: it can't be stopped, or what stopping takes first wasn't done (`stop_note`: the administrator's
        password not given)."""
        try:
            return ShutdownStatus(waiting_for_runs=await shutdown.request_stop(_asker(request)))
        except StopRefusedError as e:
            raise HTTPException(409, message(e)) from e

    @app.get("/system/ending")
    async def pending_ending(texts: _Answering) -> PendingEnding:
        """The restart or stop waiting for runs to end, who asked and when, and the queued messages waiting for it;
        `ending` is "" when none is."""
        return texts.within(await _pending(shutdown, service))

    @app.delete("/system/ending")
    async def take_back_ending(request: Request, texts: _Answering) -> PendingEnding:
        """The daemon keeps running. 409: nothing is waiting, it already went ahead, or something needs it (an
        update installed, start at boot installed again: `can_take_back` is false), so it can't be taken back."""
        try:
            shutdown.take_back(_asker(request))
        except NoEndingError as e:
            raise HTTPException(409, message(e)) from e
        return texts.within(await _pending(shutdown, service))

    @app.post("/system/ending/now")
    async def end_now(request: Request) -> CancelledRuns:
        """Cancels the runs the restart or stop waits for, so it goes ahead. 409: nothing is waiting."""
        try:
            return CancelledRuns(cancelled=shutdown.now(_asker(request)))
        except NoEndingError as e:
            raise HTTPException(409, message(e)) from e


async def _pending(shutdown: Any, service: AssistantService) -> PendingEnding:
    pending = shutdown.pending()
    if pending is None:
        return PendingEnding("", 0)
    asked = service.ending.current()
    return PendingEnding(
        pending.ending.value,
        pending.waiting_for_runs,
        pending.waiting_for_update,
        pending.can_take_back,
        pending.needed_by,
        asked.asked_by if asked else "",
        asked.asked_at if asked else "",
        await service.queued_count(settings.owner_id),
    )


def _asker(request: Request) -> str:
    """Who asked, for the log: the kind of client, and the paired device or the Unix socket."""
    device = device_of(request)
    kind = request.headers.get(CLIENT_HEADER, "") or "a client"
    return f"{kind} ({f'device {device.name}' if device else 'unix socket'})"


def _add_update_routes(app: FastAPI, updates: Any) -> None:
    """The version the daemon runs and installing a newer one (daemon/updates.py). `updates` offers status(),
    check() and start(). An `update` event tells the apps each change of its state."""

    @app.get("/system/update")
    async def update_status(texts: _Answering) -> UpdateStatus:
        """As of the last check; doesn't reach the repository."""
        return texts.within(await updates.status())

    @app.post("/system/update/check")
    async def check_for_update(texts: _Answering) -> UpdateStatus:
        """Fetches the repository and says what's new."""
        return texts.within(await updates.check())

    @app.post("/system/update")
    async def install_update(texts: _Answering) -> UpdateStatus:
        """Starts installing what's new; the daemon restarts once it's installed and no run is in progress. 409:
        nothing to install, or it can't be installed here, with why."""
        try:
            return texts.within(await updates.start())
        except UpdateError as e:
            raise HTTPException(409, message(e)) from e


def _add_log_routes(
    app: FastAPI, logs: Mapping[str, LogSource], streams: DeviceStreams, follows: StreamFollows
) -> None:
    """The daemon's log (core/logs/): its files and its process output, the latest entries or followed live, on a
    stream of its own (the terminal app, on the Unix socket) or down a client's /events stream (the web app)."""

    @app.get("/logs")
    async def logs_options() -> LogOptions:
        return await log_options(logs.values())

    @app.get("/logs/{name}")
    async def log_page(
        name: str,
        level: LogLevel | None = None,
        component: str = "",
        lines: Annotated[int, Query(ge=1, le=MAX_LINES)] = 100,
    ) -> LogPage:
        """The latest `lines` entries at `level` or above from `component`, oldest first. 400: an unknown component."""
        return await _log_source(logs, name).page(_log_query(level, component, lines))

    @app.get("/logs/{name}/follow", response_class=EventSourceResponse, responses=_EVENT_STREAM)
    async def follow_log(
        name: str,
        request: Request,
        level: LogLevel | None = None,
        component: str = "",
        lines: Annotated[int, Query(ge=1, le=MAX_LINES)] = 100,
    ) -> EventSourceResponse:
        """A `page` event like GET /logs/{name}, then an `entry` event for each new matching entry.
        Every connection, a reconnection too, starts with its page."""
        entries = _log_source(logs, name).follow(_log_query(level, component, lines))
        return EventSourceResponse(streams.guard(_log_events(entries), device_of(request)), ping=15)

    @app.put("/events/logs/{follow_id}")
    async def follow_log_on_events(follow_id: str, body: FollowLog, request: Request) -> Ok:
        """Sends a log down this client's /events stream: a `log_page` like GET /logs/{name}, then a `log_entry` for
        each new matching entry, so a browser follows it on the one connection (daemon/follows.py). Every time the
        stream opens, and asked again under the same id, it starts again with its page. 400: an unknown component;
        404: an unknown log."""
        _require_stream(request)
        source = log_source(_log_source(logs, body.name), _log_query(body.level, body.component, body.lines), follow_id)
        follows.follow(_stream_key(request), follow_id, source)
        return Ok()

    @app.delete("/events/logs/{follow_id}")
    async def unfollow_log(follow_id: str, request: Request) -> Ok:
        follows.stop(_stream_key(request), follow_id)
        return Ok()


def _add_log_level_routes(app: FastAPI, service: AssistantService) -> None:
    """The level the daemon records at (core/logs/level.py), applied without a restart."""

    @app.get("/settings/log-level")
    async def log_level() -> LogLevelSetting:
        return LogLevelSetting(level=await service.log_level())

    @app.put("/settings/log-level")
    async def set_log_level(body: LogLevelChange) -> LogLevelSetting:
        """400: an unknown level."""
        try:
            return LogLevelSetting(level=await service.set_log_level(body.level))
        except LogLevelError as e:
            raise HTTPException(400, message(e)) from e


def _add_language_routes(app: FastAPI, service: AssistantService) -> None:
    """The language of the apps' own text (core/language.py)."""

    @app.get("/settings/language")
    async def language() -> LanguageSetting:
        return LanguageSetting(language=await service.language())

    @app.put("/settings/language")
    async def set_language(body: LanguageChange) -> LanguageSetting:
        """400: an unknown language."""
        try:
            return LanguageSetting(language=await service.set_language(body.language))
        except LanguageError as e:
            raise HTTPException(400, message(e)) from e


def _add_dispatch_routes(app: FastAPI, service: AssistantService) -> None:
    """How sure routing a message from the inbox has to be (core/conversation/dispatch_setting.py)."""

    @app.get("/settings/dispatch")
    async def dispatch_setting() -> DispatchSetting:
        return await service.dispatch_setting()

    @app.put("/settings/dispatch")
    async def set_dispatch_setting(body: DispatchSetting) -> DispatchSetting:
        """400: a confidence outside 0 to 1."""
        try:
            return await service.set_dispatch_setting(body)
        except DispatchSettingError as e:
            raise HTTPException(400, message(e)) from e


def _add_plugin_router_routes(app: FastAPI, service: AssistantService) -> None:
    """Loading the plugins a message probably needs before the model answers (core/plugin_router/)."""

    @app.get("/settings/plugin-router")
    async def plugin_router_setting() -> PluginRouterSetting:
        return await service.plugin_router_setting()

    @app.put("/settings/plugin-router")
    async def set_plugin_router_setting(body: PluginRouterSetting, texts: _Answering) -> PluginRouterSaved:
        """Turned on, its model is tried, and the answer says why when it didn't answer; it's saved all the same. 400:
        a provider without decision models, no model, or a threshold outside 0 to 1."""
        try:
            return texts.within(await service.set_plugin_router_setting(body))
        except PluginRouterSettingError as e:
            raise HTTPException(400, message(e)) from e

    @app.get("/settings/plugin-router/models")
    async def decision_models(provider: str) -> list[ModelOption]:
        """The provider's decision models to pick from, the one to suggest first. 400: it can't be reached."""
        try:
            return await service.decision_models(provider)
        except ModelSettingsError as e:
            raise HTTPException(400, message(e)) from e


def _log_source(logs: Mapping[str, LogSource], name: str) -> LogSource:
    if name not in logs:
        raise HTTPException(404, said("No log named {name}.", name=name))
    return logs[name]


def _log_query(level: LogLevel | None, component: str, lines: int) -> LogQuery:
    try:
        return LogQuery(level or "", component, lines)
    except LogQueryError as e:
        raise HTTPException(400, message(e)) from e


async def _log_events(entries: AsyncGenerator[LogPage | LogEntry]):
    # Closed with the stream, so a followed journal's journalctl stops at once.
    async with contextlib.aclosing(entries):
        async for item in entries:
            kind = "entry" if isinstance(item, LogEntry) else "page"
            yield {"event": kind, "data": json.dumps(asdict(item))}


async def _sse(events):
    async for event_id, event in events:
        if event is None:
            yield {"id": str(event_id), "event": END, "data": "{}"}
        else:
            yield {"id": str(event_id), "data": json.dumps(event)}


async def _bus_events(
    service: AssistantService,
    after: int,
    clients: ClientRegistry,
    client: tuple[str, str, str, str],
    headers: Mapping[str, str],
):
    """The client is listed as connected for as long as it reads the stream. Text written with `said` in an event
    (what a restart waits for) goes in the language of the app reading it, as the language is then."""
    key = clients.add(*client)
    try:
        async for event in service.bus.subscribe(after):
            data = event.data
            if holds_said(data):
                data = (await service.texts(headers.get(LANGUAGE_HEADER))).within(data)
            yield {"id": str(event.id), "event": event.kind, "data": json.dumps(data)}
    finally:
        clients.remove(key)


def resume_point(last_id: int, last_event_id: str | None, after: int | None) -> int:
    """The event id a bus stream starts after: the one the client last received, or the latest."""
    if last_event_id:
        return int(last_event_id)
    return last_id if after is None else after


def _client_id(request: Request) -> str:
    return request.headers.get(CLIENT_ID_HEADER, "")


def _app_session(request: Request, channel: str, thread_id: str) -> Session:
    """With the client that sends it, kept with a run held while an update installs: when the inbox sends its
    message on after the update, that client is told where it went (daemon/held.py)."""
    return Session(settings.owner_id, channel, thread_id, from_app(_client_id(request)))


def _require_stream(request: Request) -> None:
    if not _client_id(request):
        raise HTTPException(400, "Only a client that names itself (X-Lo9i-Client-Id) has a stream to follow on")


def _stream_key(request: Request) -> StreamKey:
    """Whose /events stream: a client's on its device, so no other device can send to it."""
    device = device_of(request)
    return device.id if device else "", _client_id(request)


def _client(request: Request) -> tuple[str, str, str, str]:
    """(id, kind, transport, device id). Connections on the Unix socket have no peer address and no device."""
    peer = request.client
    transport = f"{peer.host}:{peer.port}" if peer and peer.host else "unix socket"
    device = device_of(request)
    client_id, kind = request.headers.get(CLIENT_ID_HEADER, ""), request.headers.get(CLIENT_HEADER, "")
    return client_id, kind, transport, device.id if device else ""
