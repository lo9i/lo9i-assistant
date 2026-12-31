// The daemon's HTTP API for the web UI, grouped like src/lo9i/client/daemon_client: the
// conversation on the client, every other area as a group.
import { ApiError } from "./errors";
import type { CardLayout } from "../card";
import type { components } from "./schema";
import { resumableEvents, type ReconnectPolicy } from "./reconnect";
import { LogStreams } from "./logStreams";
import { RunStreams } from "./runStreams";
import type { Transport } from "./transport";
import type {
  AboutYou,
  AboutYouStatus,
  Agent,
  AgentFolders,
  Alert,
  ApprovalRequest,
  ApprovalRequired,
  BackgroundItem,
  BackgroundSubagent,
  DoctorPage,
  DiskReport,
  CleanPlan,
  CleanReport,
  EndedProcess,
  Approval,
  ProcessTree,
  SetupReport,
  LoopStatus,
  ProactivePage,
  ProactiveSettings,
  ProactiveWork,
  Notification,
  HomePage,
  HomeSection,
  BusEvent,
  ChannelStatus,
  ConnectedClient,
  Conversation,
  ConversationModel,
  FollowUpCheck,
  ConversationModels,
  ConversationStats,
  Decision,
  Device,
  Dispatched,
  EmailAccount,
  EmailProvider,
  EmailSettings,
  EmailSignIn,
  Episode,
  Fact,
  FileDiff,
  FilePreview,
  FolderContents,
  FolderRefresh,
  Pasted,
  Handoff,
  HostStatus,
  ImportReport,
  ExportReady,
  SavedHost,
  MoveRequest,
  MoveStatus,
  InstalledFromRepository,
  Job,
  KeptKeys,
  LanguageSetting,
  LogEvent,
  LogLevelSetting,
  LogOptions,
  LogPage,
  LogQuery,
  McpProbe,
  McpServerChange,
  McpServerSettings,
  McpServerStatus,
  Me,
  MemorySnapshot,
  ModelChange,
  BackupModelStatus,
  BackupModelAdd,
  ModelOption,
  ModelProvider,
  ModelStatus,
  Page,
  PairingCode,
  Passkey,
  PasskeyCeremony,
  PendingEnding,
  PageItem,
  PluginBadges,
  PluginSettings,
  PluginSettingsChange,
  PluginSignInStart,
  PluginUpdate,
  PluginUpdateChecks,
  PromptSection,
  Removed,
  Repository,
  RepositoryContents,
  RepositoryPlugins,
  RunEvent,
  DispatchSetting,
  PluginRouterSaved,
  PluginRouterSetting,
  RunInProgress,
  RunningTask,
  TaskMessageSent,
  TaskSession,
  AgentSubagent,
  TaskSessionDetails,
  ServerValues,
  SubagentDetails,
  SavedFile,
  Session,
  ShownCall,
  ReceivedMessage,
  ConversationContext,
  ShownConversation,
  ShownMessage,
  ShutdownStatus,
  SignedIn,
  SignInWays,
  Importables,
  ImportOutcome,
  Skill,
  SkillSummary,
  SpeechStatus,
  SpendingLimits,
  SpendingStatus,
  StartingContext,
  StartupStatus,
  TokenReport,
  UpdateStatus,
  UploadedFile,
  UsageReport,
  VoiceCallAnswer,
  VoiceCallSettings,
  WebSearchStatus,
  SandboxStatus,
  Suggested,
} from "./types";

type Schemas = components["schemas"];

// The web UI keeps the bus stream for its whole session, so it waits out a daemon restart.
const BUS_RECONNECT: ReconnectPolicy = { delayMs: 2000 };

/** A conversation that works on something outside, by its link. */
export type WorkingOn = { threadId: string; title: string };
/** How the agent's latest work on a link goes; `at` is when it ended, or was asked for while it runs ("" unknown). */
export type LinkWork = Schemas["LinkWork"];

export class ConversationsGroup {
  constructor(private readonly transport: Transport) {}

  list(): Promise<Conversation[]> {
    return this.transport.request("GET", "/conversations");
  }

  /** A page of them, newest activity first, without the inbox and those asked from a plugin's page: with `query`, those
   * whose title holds it or whose messages hold its words. */
  page(query: string, page: Page): Promise<Conversation[]> {
    return this.transport.request("GET", `/conversations${pageQuery(page, { chats: "true", ...(query ? { q: query } : {}) })}`);
  }

  /** One conversation as `list` has it; null when it isn't listed (a new one before its first message, one deleted). */
  async get(threadId: string): Promise<Conversation | null> {
    try {
      return await this.transport.request<Conversation>("GET", `/conversations/${encodeURIComponent(threadId)}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  }

  messages(threadId: string): Promise<ShownMessage[]> {
    return this.transport.request("GET", `/conversations/${encodeURIComponent(threadId)}/messages`);
  }

  /** Its messages up to its runs in progress, and those runs, oldest first, to follow from their start (`followRun`)
   * as if the page had been watching them. */
  live(threadId: string): Promise<ShownConversation> {
    return this.transport.request("GET", `/conversations/${encodeURIComponent(threadId)}/live`);
  }

  /** A tool call in full, which `messages` shows only the start of when it's `partial`. Throws ApiError (404) when
   * the conversation has no such call. */
  toolCall(threadId: string, callId: string): Promise<ShownCall> {
    const path = `/conversations/${encodeURIComponent(threadId)}/tool-calls/${encodeURIComponent(callId)}`;
    return this.transport.request("GET", path);
  }

  /** A step inside a tool call in full (a delegate call's, a handed-off agent's), by its place from 0. */
  toolCallStep(threadId: string, callId: string, index: number): Promise<ShownCall> {
    const path = `/conversations/${encodeURIComponent(threadId)}/tool-calls/${encodeURIComponent(callId)}/steps/${index}`;
    return this.transport.request("GET", path);
  }

  /** A user message as the model received it, in its parts (turn header, text, notes, data from outside). Throws
   * ApiError (404) when the conversation has no such message. */
  received(threadId: string, messageId: string): Promise<ReceivedMessage> {
    const path = `/conversations/${encodeURIComponent(threadId)}/messages/${encodeURIComponent(messageId)}/received`;
    return this.transport.request("GET", path);
  }

  /** What applies to the whole conversation on its next run: its system prompt by section, loaded plugin tools, pinned
   * skills. */
  context(threadId: string): Promise<ConversationContext> {
    return this.transport.request("GET", `/conversations/${encodeURIComponent(threadId)}/context`);
  }

  /** The conversation the first message of a new one continues, by `text` and what the `voice` recordings say; "" for
   * the new one. Sends nothing. */
  async route(text: string, voice: File[] = []): Promise<string> {
    const form = new FormData();
    form.append("text", text);
    voice.forEach((file) => form.append("files", file, file.name));
    return (await this.transport.request<Schemas["Routed"]>("POST", "/routes", form)).thread_id;
  }

  /** Its messages, tokens and tool calls, and when it started and was last written in; all zero for a new one. */
  stats(threadId: string): Promise<ConversationStats> {
    return this.transport.request("GET", `/conversations/${encodeURIComponent(threadId)}/stats`);
  }

  /** What its run stopped to ask and still waits for, whoever started it; answered with `resume`. */
  async approvals(threadId: string): Promise<ApprovalRequired[]> {
    const path = `/conversations/${encodeURIComponent(threadId)}/approvals`;
    const waiting = await this.transport.request<Schemas["ApprovalRequired"][]>("GET", path);
    return waiting.map((a) => ({ type: "ApprovalRequired", interrupt_id: a.interrupt_id, request: a.request as ApprovalRequest }));
  }

  /** Deletes its messages, its place in the list, and the files sent in it. Fails while a client is on it. */
  async delete(threadId: string): Promise<void> {
    await this.transport.request("DELETE", `/conversations/${encodeURIComponent(threadId)}`);
  }

  /** Everything it started that goes on in the background, and how the latest ended: those running first. */
  backgroundWork(threadId: string): Promise<BackgroundItem[]> {
    return this.transport.request("GET", `/conversations/${encodeURIComponent(threadId)}/background-work`);
  }

  /** The checks the assistant scheduled for itself there, still to run, soonest first. */
  followUps(threadId: string): Promise<FollowUpCheck[]> {
    return this.transport.request("GET", `/conversations/${encodeURIComponent(threadId)}/follow-ups`);
  }

  /** Throws ApiError (404) when it isn't scheduled any more (it ran, or was cancelled). */
  async cancelFollowUp(threadId: string, checkId: string): Promise<void> {
    const path = `/conversations/${encodeURIComponent(threadId)}/follow-ups/${encodeURIComponent(checkId)}`;
    await this.transport.request("DELETE", path);
  }

  /** The user saw it: it's no longer unread. */
  async markRead(threadId: string): Promise<void> {
    await this.transport.request("POST", `/conversations/${encodeURIComponent(threadId)}/read`);
  }

  /** The skills pinned to the conversation, in the order they were pinned. */
  async pinned(threadId: string): Promise<string[]> {
    return (await this.transport.request<Schemas["PinnedSkills"]>("GET", this.pinPath(threadId))).skills;
  }

  /** Takes effect from the next message. Throws ApiError (404) for an unknown skill. */
  async pin(threadId: string, name: string): Promise<string[]> {
    const path = `${this.pinPath(threadId)}/${encodeURIComponent(name)}`;
    return (await this.transport.request<Schemas["PinnedSkills"]>("PUT", path)).skills;
  }

  async unpin(threadId: string, name: string): Promise<string[]> {
    const path = `${this.pinPath(threadId)}/${encodeURIComponent(name)}`;
    return (await this.transport.request<Schemas["PinnedSkills"]>("DELETE", path)).skills;
  }

  /** The model the conversation answers with: the main one (`main`) until another is picked. */
  model(threadId: string): Promise<ConversationModel> {
    return this.transport.request("GET", `/conversations/${encodeURIComponent(threadId)}/model`);
  }

  /** The models a conversation can answer with, and the main one's id. Throws ApiError (400) when the provider
   * couldn't say. */
  models(): Promise<ConversationModels> {
    return this.transport.request("GET", "/models");
  }

  /** From the next message on; "" goes back to the main model. In a conversation with messages, the model gets a
   * summary of them instead, and a note there says so. Throws ApiError (409) while a reply runs there or waits for an
   * answer. */
  setModel(threadId: string, model: string): Promise<ConversationModel> {
    return this.transport.request("PUT", `/conversations/${encodeURIComponent(threadId)}/model`, { model });
  }

  /** The agents installed plugins bring: /<command> hands a conversation to one. */
  agents(): Promise<Agent[]> {
    return this.transport.request("GET", "/agents");
  }

  /** The folders to offer for /<command>: the workspace and the ones used before. */
  agentFolders(): Promise<AgentFolders> {
    return this.transport.request("GET", "/agents/folders");
  }

  /** The agent the conversation is handed to; null while the assistant answers. */
  async agent(threadId: string): Promise<Handoff | null> {
    const found = await this.transport.request<Schemas["ConversationAgent"]>("GET", this.agentPath(threadId));
    return found.handoff ?? null;
  }

  /** From the next message the agent answers, working in `folder`. Throws ApiError (400) for an unknown agent or folder. */
  async handTo(threadId: string, command: string, folder: string): Promise<Handoff> {
    const found = await this.transport.request<Schemas["ConversationAgent"]>("PUT", this.agentPath(threadId), { command, folder });
    return found.handoff as Handoff;
  }

  /** The conversation that works on `link` (a pull request); null while there's none. */
  async workingOn(link: string): Promise<WorkingOn | null> {
    const path = `/work-conversations?link=${encodeURIComponent(link)}`;
    const { thread_id, title } = await this.transport.request<Schemas["WorkConversation"]>("GET", path);
    return thread_id ? { threadId: thread_id, title: title ?? "" } : null;
  }

  /** From now on `threadId` works on `link`, in place of the one before. */
  async keepWorkingOn(link: string, threadId: string): Promise<void> {
    await this.transport.request("PUT", "/work-conversations", { link, thread_id: threadId });
  }

  /** Has the agent `command` work on `link`, told `text`, in the conversation that works on it, or in a new one handed
   * to it in `folder` (none, or `fresh`). `started` is false when it was working on it already: nothing was sent, and
   * `threadId` is where it does. Throws ApiError (400) for an unknown agent or folder. */
  async askForWork(
    link: string,
    command: string,
    folder: string,
    text: string,
    fresh = false,
  ): Promise<{ threadId: string; started: boolean }> {
    const body = { link, command, folder, text, new: fresh };
    const asked = await this.transport.request<Schemas["WorkAsked"]>("POST", "/work-conversations/work", body);
    return { threadId: asked.thread_id, started: asked.started };
  }

  /** How the agent's work on each link goes; those nothing was asked for are left out. */
  workStates(links: string[]): Promise<LinkWork[]> {
    return this.transport.request("POST", "/work-conversations/states", { links });
  }

  /** The assistant answers again from the next message. */
  async takeBack(threadId: string): Promise<void> {
    await this.transport.request("DELETE", this.agentPath(threadId));
  }

  /** Passes a message, and the files sent with it, on to the agent while it works on the conversation's last one;
   * it takes it between its steps. Throws ApiError (409) when it isn't working, or can't take messages while it
   * works. */
  async messageAgent(threadId: string, text: string, files: File[] = []): Promise<void> {
    const form = new FormData();
    form.append("text", text);
    files.forEach((file) => form.append("files", file, file.name));
    await this.transport.request("POST", `${this.agentPath(threadId)}/messages`, form);
  }

  /** Stops the agent's step in progress; it waits for the next message. Throws ApiError (409) as messageAgent. */
  async interruptAgent(threadId: string): Promise<void> {
    await this.transport.request("POST", `${this.agentPath(threadId)}/interrupt`);
  }

  /** Sends `text` instead of a message the agent hasn't got to yet (its id, as UserSaid gave it), with its files.
   * Throws ApiError: 409 when the agent took it first, isn't working, or can't take messages back. */
  async editAgentMessage(threadId: string, messageId: string, text: string): Promise<void> {
    await this.transport.request("PUT", this.agentMessagePath(threadId, messageId), { text });
  }

  /** Takes back a message the agent hasn't got to yet. Throws ApiError (409) as editAgentMessage. */
  async withdrawAgentMessage(threadId: string, messageId: string): Promise<void> {
    await this.transport.request("DELETE", this.agentMessagePath(threadId, messageId));
  }

  private agentMessagePath(threadId: string, messageId: string): string {
    return `${this.agentPath(threadId)}/messages/${encodeURIComponent(messageId)}`;
  }

  private agentPath(threadId: string): string {
    return `/conversations/${encodeURIComponent(threadId)}/agent`;
  }

  private pinPath(threadId: string): string {
    return `/conversations/${encodeURIComponent(threadId)}/pinned`;
  }
}

export class FilesGroup {
  constructor(private readonly transport: Transport) {}

  /** The files in the user's conversations, sent by them or brought by tool results, newest first: those matching
   * `query` (name, type, where it came from or conversation), the `page` of them or all. */
  list(query = "", page?: Page): Promise<UploadedFile[]> {
    return this.transport.request("GET", `/files${pageQuery(page, query ? { q: query } : {})}`);
  }

  /** Those in one conversation, newest first. */
  ofConversation(threadId: string): Promise<UploadedFile[]> {
    return this.transport.request("GET", `/conversations/${encodeURIComponent(threadId)}/files`);
  }

  /** How many files match `query`, for the page controls. */
  async count(query = ""): Promise<number> {
    const path = `/files/count${pageQuery(undefined, query ? { q: query } : {})}`;
    return (await this.transport.request<Schemas["FileCount"]>("GET", path)).total;
  }

  /** Deletes those files from disk; the messages that refer to them stay. Returns the paths deleted, which leave out
   * those the list doesn't have (gone already). */
  async delete(paths: string[]): Promise<string[]> {
    return (await this.transport.request<Schemas["DeletedFiles"]>("POST", "/files/delete", { paths })).deleted;
  }

  /** A file's content, to show or save. Throws ApiError (404) when it isn't there any more. */
  content(file: Pick<UploadedFile, "path">): Promise<Blob> {
    return this.transport.blob("GET", `/files/content?path=${encodeURIComponent(file.path)}`);
  }
}

/** A folder as the folder panel shows it: the one a conversation is handed to, the home folder, or one a plugin's page
 * opens. Paths are relative to it, "" for itself. Every call throws ApiError: 400 for a path outside it or one it hides,
 * 404 for one that's gone, or a conversation not handed to an agent. */
export class ShownFolder {
  /** `folder` is its full path, for one shown by it. `hasChanges`: whether it's shown with what git says changed
   * (`refresh`, `diff`); the home folder isn't. */
  constructor(
    private readonly transport: Transport,
    private readonly base: string,
    readonly hasChanges: boolean,
    private readonly folder?: string,
  ) {}

  /** The files and folders in `path`, folders first; hidden ones (named with a dot) only when `hidden`. */
  contents(path = "", hidden = false): Promise<FolderContents> {
    return this.transport.request("GET", this.at("", path) + hiddenQuery(hidden));
  }

  /** Each of `folders` as `contents` lists it, and what git says changed, in one request that asks git once: the panel's
   * refresh. A folder that can't be read (gone since) says why in its `error`. */
  refresh(folders: string[], hidden = false): Promise<FolderRefresh> {
    return this.transport.request("GET", this.at("/refresh", ...folders) + hiddenQuery(hidden));
  }

  /** A file as text (none when it isn't text), with the version it was read as, to save it with. */
  file(path: string): Promise<FilePreview> {
    return this.transport.request("GET", this.at("/file", path));
  }

  /** Saves a file read as `version`. Throws ApiError (409), with nothing saved, when it changed since. */
  save(path: string, text: string, version: string): Promise<SavedFile> {
    return this.transport.request("PUT", this.at("/file", path), { text, version });
  }

  /** What changed in a file git lists as changed, as `git diff` shows it (a new file whole); 404 for any other. */
  diff(path: string): Promise<FileDiff> {
    return this.transport.request("GET", this.at("/diff", path));
  }

  /** Moves a file to the system's trash, never a folder. Throws ApiError (403) while deleting is off
   * (FoldersGroup.deleting). */
  async delete(path: string): Promise<void> {
    await this.transport.request("DELETE", this.at("/file", path));
  }

  /** Puts a file or folder ("" for itself) on the Mac's clipboard as Finder's Copy does, so Paste in Finder copies it.
   * Throws ApiError (503) when it can't (not a Mac, nobody logged in to take it). */
  async copy(path: string): Promise<void> {
    await this.transport.request("POST", this.at("/clipboard", path));
  }

  /** Copies the files on the Mac's clipboard (copied by Finder or the panel) into the folder at `path` ("" for itself),
   * or the one holding the file there, as Finder's Paste does: a name taken gets " copy". None when the clipboard held no
   * files. Throws ApiError (503) when it can't be read. */
  paste(path: string): Promise<Pasted> {
    return this.transport.request("POST", this.at("/paste", path));
  }

  private at(route: string, ...paths: string[]): string {
    const query = paths.map((path) => `path=${encodeURIComponent(path)}`);
    if (this.folder !== undefined) query.unshift(`folder=${encodeURIComponent(this.folder)}`);
    return `${this.base}${route}?${query.join("&")}`;
  }
}

export class FoldersGroup {
  constructor(private readonly transport: Transport) {}

  /** The folder the conversation is handed to. */
  handed(threadId: string): ShownFolder {
    return new ShownFolder(this.transport, `/conversations/${encodeURIComponent(threadId)}/agent/folder`, true);
  }

  /** The user's home folder, shown beside a conversation not handed to an agent. */
  home(): ShownFolder {
    return new ShownFolder(this.transport, "/folders/home", false);
  }

  /** Any folder of the user's, by its full path (or from ~): one a plugin's page opens. */
  at(folder: string): ShownFolder {
    return new ShownFolder(this.transport, "/folders/at", true, folder);
  }

  /** Whether the panel may delete files (this folder's or the handed one's); off until the user turns it on. */
  async deleting(): Promise<boolean> {
    return (await this.transport.request<Schemas["FolderDeleting"]>("GET", "/settings/folder-deleting")).enabled;
  }

  async setDeleting(enabled: boolean): Promise<boolean> {
    return (await this.transport.request<Schemas["FolderDeleting"]>("PUT", "/settings/folder-deleting", { enabled })).enabled;
  }
}

export class IdentityGroup {
  constructor(private readonly transport: Transport) {}

  async name(): Promise<string> {
    return (await this.transport.request<Schemas["AssistantName"]>("GET", "/assistant")).name;
  }

  /** The name as saved (trimmed). Throws ApiError (400) for an invalid one. */
  async rename(name: string): Promise<string> {
    return (await this.transport.request<Schemas["AssistantName"]>("PUT", "/assistant", { name })).name;
  }
}

export class JobsGroup {
  constructor(private readonly transport: Transport) {}

  list(): Promise<Job[]> {
    return this.transport.request("GET", "/jobs");
  }

  setEnabled(name: string, enabled: boolean): Promise<Job> {
    return this.transport.request("PATCH", `/jobs/${encodeURIComponent(name)}`, { enabled });
  }

  async delete(name: string): Promise<void> {
    await this.transport.request("DELETE", `/jobs/${encodeURIComponent(name)}`);
  }

  /** The whole reply of the job's run that started `at`; its record keeps only the end of it. */
  async runReply(name: string, at: string): Promise<string> {
    const reply: Schemas["JobRunReply"] = await this.transport.request(
      "GET",
      `/jobs/${encodeURIComponent(name)}/reply?at=${encodeURIComponent(at)}`,
    );
    return reply.text;
  }
}

/** The chat channels installed as plugins (Telegram, Slack): what each shows for setting it up, and its buttons. */
export class ChannelsGroup {
  constructor(private readonly transport: Transport) {}

  list(): Promise<ChannelStatus[]> {
    return this.transport.request("GET", "/channels");
  }

  /** Presses a setup button (a SetupItem of kind "action"). Throws ApiError (409) when the channel isn't connected. */
  async press(name: string, action: string): Promise<void> {
    await this.transport.request("POST", `/channels/${encodeURIComponent(name)}/actions/${encodeURIComponent(action)}`);
  }
}

export class WebSearchGroup {
  constructor(private readonly transport: Transport) {}

  status(): Promise<WebSearchStatus> {
    return this.transport.request("GET", "/integrations/web-search");
  }

  /** Checks the Brave Search API key with one search, then saves it. Throws ApiError (400) when Brave refuses it. */
  setBraveKey(key: string): Promise<WebSearchStatus> {
    return this.transport.request("PUT", "/integrations/web-search/brave-key", { key });
  }

  removeBraveKey(): Promise<WebSearchStatus> {
    return this.transport.request("DELETE", "/integrations/web-search/brave-key");
  }
}

/** The bash sandbox: whether the assistant's commands run in a container, and whether one can run here. */
export class SandboxGroup {
  constructor(private readonly transport: Transport) {}

  status(): Promise<SandboxStatus> {
    return this.transport.request("GET", "/settings/bash-sandbox");
  }

  /** Turning it on downloads its image first. Throws ApiError (400) saying why when it can't be turned on. */
  setEnabled(enabled: boolean): Promise<SandboxStatus> {
    return this.transport.request("PUT", "/settings/bash-sandbox", { enabled });
  }
}

export class SpeechGroup {
  constructor(private readonly transport: Transport) {}

  settings(): Promise<SpeechStatus> {
    return this.transport.request("GET", "/settings/speech");
  }

  /** Used from the next voice message. Throws ApiError (400) for an unknown model or language. */
  /** `decoding`: "accurate" (beam search) or "fast" (greedy); left out, it stays as it is. */
  change(model: string, languages: string[], decoding?: SpeechStatus["decoding"]): Promise<SpeechStatus> {
    return this.transport.request("PUT", "/settings/speech", { model, languages, decoding });
  }

  /** When replies are also spoken ("off", "voice", "always"), and in which voice. */
  changeReplies(spokenReplies: SpeechStatus["spoken_replies"], voice: string): Promise<SpeechStatus> {
    return this.transport.request("PUT", "/settings/speech/replies", { spoken_replies: spokenReplies, voice });
  }

  /** The text read aloud on the host, as WAV. `voice` "" uses the reply voice. */
  speak(text: string, voice = ""): Promise<Blob> {
    return this.transport.blob("POST", "/speech", { text, voice });
  }
}

/** Live voice calls (core/voice/): the OpenAI key they use, and starting and ending one. The call's audio goes between
 * the browser and OpenAI; the daemon passes the offer on and the answer back, and keeps a connection on the call. */
export class VoiceCallsGroup {
  constructor(private readonly transport: Transport) {}

  settings(): Promise<VoiceCallSettings> {
    return this.transport.request("GET", "/settings/voice-calls");
  }

  /** Throws ApiError (400) when OpenAI doesn't accept it. */
  setKey(key: string): Promise<VoiceCallSettings> {
    return this.transport.request("PUT", "/settings/voice-calls/key", { key });
  }

  removeKey(): Promise<VoiceCallSettings> {
    return this.transport.request("DELETE", "/settings/voice-calls/key");
  }

  /** The voice calls speak in, from the next one. Throws ApiError (400) for one that isn't among `voices`. */
  setVoice(voice: string): Promise<VoiceCallSettings> {
    return this.transport.request("PUT", "/settings/voice-calls/voice", { voice });
  }

  /** OpenAI's answer to the browser's SDP offer. Throws ApiError: 409 with no OpenAI key, in the inbox or with a call
   * on there already, 502 when OpenAI refuses. */
  start(threadId: string, sdp: string): Promise<VoiceCallAnswer> {
    return this.transport.request("POST", `/conversations/${encodeURIComponent(threadId)}/voice-call`, { sdp });
  }

  /** Hangs up; false when no such call was on. */
  async end(callId: string): Promise<boolean> {
    return (await this.transport.request<Schemas["VoiceCallEnded"]>("DELETE", `/voice-calls/${encodeURIComponent(callId)}`)).ended;
  }
}

export class ModelGroup {
  constructor(private readonly transport: Transport) {}

  /** How sure routing a message from the inbox has to be to continue a conversation; below it, a new one starts. */
  dispatch(): Promise<DispatchSetting> {
    return this.transport.request("GET", "/settings/dispatch");
  }

  /** 400 (ApiError): a confidence outside 0 to 1. */
  setDispatch(setting: DispatchSetting): Promise<DispatchSetting> {
    return this.transport.request("PUT", "/settings/dispatch", setting);
  }

  /** Whether a local model picks the plugins to load before each reply, and how it's asked. */
  pluginRouter(): Promise<PluginRouterSetting> {
    return this.transport.request("GET", "/settings/plugin-router");
  }

  /** Turned on, its model is tried: `problem` says why it didn't answer. 400 (ApiError): no model picked, or a
   * threshold outside 0 to 1. */
  setPluginRouter(setting: PluginRouterSetting): Promise<PluginRouterSaved> {
    return this.transport.request("PUT", "/settings/plugin-router", setting);
  }

  /** The provider's decision models, the one to suggest first. 400 (ApiError): it can't be reached. */
  decisionModels(provider: string): Promise<ModelOption[]> {
    return this.transport.request("GET", `/settings/plugin-router/models?provider=${encodeURIComponent(provider)}`);
  }

  /** Providers to pick from, with the models to suggest. */
  providers(): Promise<ModelProvider[]> {
    return this.transport.request("GET", "/settings/model/providers");
  }

  status(): Promise<ModelStatus> {
    return this.transport.request("GET", "/settings/model");
  }

  /** Checks that both models answer, then uses them. An empty key keeps the current one when the
   * provider stays the same. Throws ApiError (400) when a model doesn't answer. */
  set(change: ModelChange): Promise<ModelStatus> {
    return this.transport.request("PUT", "/settings/model", change);
  }

  /** The provider's models for these values, to pick from; empty when it can't list them. A key left
   * empty uses the saved one. Throws ApiError (400) when the provider refuses the key. */
  available(provider: string, values: Record<string, string>): Promise<ModelOption[]> {
    return this.transport.request("POST", "/settings/model/available", { provider, values });
  }

  /** Back to the model in .env. */
  reset(): Promise<ModelStatus> {
    return this.transport.request("DELETE", "/settings/model");
  }

  /** The backup models, in the order they're tried when the model fails on the provider's side. */
  backups(): Promise<BackupModelStatus[]> {
    return this.transport.request("GET", "/settings/model/backups");
  }

  /** Adds it last once it answers; on the main model's provider, values left empty take the main model's. Throws
   * ApiError (400) when it doesn't answer. */
  addBackup(backup: BackupModelAdd): Promise<BackupModelStatus[]> {
    return this.transport.request("POST", "/settings/model/backups", backup);
  }

  orderBackups(ids: string[]): Promise<BackupModelStatus[]> {
    return this.transport.request("PUT", "/settings/model/backups/order", { ids });
  }

  removeBackup(id: string): Promise<BackupModelStatus[]> {
    return this.transport.request("DELETE", `/settings/model/backups/${encodeURIComponent(id)}`);
  }
}

/** The system prompt texts the user edits: the persona, the operating instructions and the channel hints. An
 * edit is used from the next message in each conversation; a `prompts` event tells when one changes. */
export class PromptsGroup {
  constructor(private readonly transport: Transport) {}

  list(): Promise<PromptSection[]> {
    return this.transport.request("GET", "/settings/prompts");
  }

  /** Saving the built-in text drops the edit. Throws ApiError (400) for an empty text. */
  save(name: string, text: string): Promise<PromptSection> {
    return this.transport.request("PUT", `/settings/prompts/${encodeURIComponent(name)}`, { text });
  }

  /** Keeps the edit as it is after its built-in text changed (`built_in_changes`), which isn't said again. */
  keep(name: string): Promise<PromptSection> {
    return this.transport.request("POST", `/settings/prompts/${encodeURIComponent(name)}/kept`);
  }

  /** Back to the built-in text. */
  reset(name: string): Promise<PromptSection> {
    return this.transport.request("DELETE", `/settings/prompts/${encodeURIComponent(name)}`);
  }
}

export class EmailGroup {
  constructor(private readonly transport: Transport) {}

  /** Mail providers to pick from, so only the address and the password are typed. */
  providers(): Promise<EmailProvider[]> {
    return this.transport.request("GET", "/integrations/email/providers");
  }

  /** The default account first. */
  accounts(): Promise<EmailAccount[]> {
    return this.transport.request("GET", "/integrations/email/accounts");
  }

  /** Checks the logins with the servers, then saves. Throws ApiError (400) when they fail. */
  add(settings: EmailSettings): Promise<EmailAccount> {
    return this.transport.request("POST", "/integrations/email/accounts", settings);
  }

  /** Changes the sign-in; an empty password keeps the saved one. Throws ApiError (400) when it fails. */
  update(id: string, settings: EmailSettings): Promise<EmailAccount> {
    return this.transport.request("PUT", this.path(id), settings);
  }

  /** Only the name; the sign-in stays. Throws ApiError (400) when another account has it. */
  rename(id: string, label: string): Promise<EmailAccount> {
    return this.transport.request("PUT", `${this.path(id)}/label`, { label });
  }

  makeDefault(id: string): Promise<EmailAccount> {
    return this.transport.request("PUT", `${this.path(id)}/default`);
  }

  /** Who the assistant emails without asking, from any account, besides the user's own accounts. */
  async recipients(): Promise<string[]> {
    return (await this.transport.request<{ addresses: string[] }>("GET", "/integrations/email/recipients")).addresses;
  }

  async setRecipients(addresses: string[]): Promise<string[]> {
    const body = { addresses };
    return (await this.transport.request<{ addresses: string[] }>("PUT", "/integrations/email/recipients", body)).addresses;
  }

  /** Announce new mail on an installed channel (its name), or nowhere (""). Throws ApiError (400) when reading isn't set up. */
  setNewMailAlerts(id: string, channel: string): Promise<EmailAccount> {
    return this.transport.request("PUT", `${this.path(id)}/alerts`, { channel });
  }

  async remove(id: string): Promise<void> {
    await this.transport.request("DELETE", this.path(id));
  }

  /** The provider's sign-in page (OAuth); the browser comes back to `redirect_uri`, the /oauth page. */
  async startSignIn(body: EmailSignIn): Promise<string> {
    return (await this.transport.request<{ url: string }>("POST", "/integrations/email/oauth/start", body)).url;
  }

  private path(id: string): string {
    return `/integrations/email/accounts/${encodeURIComponent(id)}`;
  }
}

export class OAuthGroup {
  constructor(private readonly transport: Transport) {}

  /** The /oauth page's last step, for an email account or a remote MCP server: works in a browser
   * that isn't paired; the one-time state is the proof. */
  finish(state: string, code: string): Promise<SignedIn> {
    return this.transport.request("POST", "/oauth/finish", { state, code });
  }
}

export class RepositoriesGroup {
  constructor(private readonly transport: Transport) {}

  /** Everything removed plugins left kept: each plugin's keys while it isn't installed again (no `repository`),
   * and each private repository's token nothing needs any more (no `plugin`). */
  keptKeys(): Promise<KeptKeys[]> {
    return this.transport.request("GET", "/plugins/keys");
  }

  /** Delete what a removed plugin left kept: its keys, its private repository's token. */
  async forgetKeys(kept: KeptKeys): Promise<void> {
    await this.transport.request("POST", "/plugins/keys/forget", kept);
  }

  /** The repositories plugins are listed from: the official extras first, then the ones the user added. */
  list(): Promise<Repository[]> {
    return this.transport.request("GET", "/repositories");
  }

  /** Lists a repository's plugins too; `token` reads a private one. Fails when it's listed already, can't be read, or offers none. */
  add(url: string, token = ""): Promise<Repository> {
    return this.transport.request("POST", "/repositories", token ? { url, token } : { url });
  }

  /** Stops listing it; what was installed from it stays. The extras can't be removed. */
  async remove(url: string): Promise<void> {
    await this.transport.request("POST", "/repositories/remove", { url });
  }

  /** What every listed repository offers, each plugin saying whether it's installed; one that can't be read has an error.
   * `cached`: as each one offered it when last read, at once, reaching only those never read. */
  plugins(cached = false): Promise<RepositoryPlugins[]> {
    return this.transport.request("GET", cached ? "/repositories/plugins?cached=true" : "/repositories/plugins");
  }

  /** The plugins (MCP servers and skills) a repository offers, the assistant's extras when no url is given. */
  browse(url?: string): Promise<RepositoryContents> {
    return this.transport.request("POST", "/repositories/browse", url ? { url } : {});
  }

  /** Installs from a repository, the assistant's extras when no url is given. Servers carry the values for their fields; secret ones go straight to the daemon. */
  install(skills: string[], servers: ServerValues[], url?: string): Promise<InstalledFromRepository> {
    return this.transport.request("POST", "/repositories/install", url ? { skills, servers, url } : { skills, servers });
  }

  /** Installed plugins the extras have a newer version of, as of the daemon's last check. Empty while checks are off. */
  updates(): Promise<PluginUpdate[]> {
    return this.transport.request("GET", "/repositories/updates");
  }

  /** Whether the daemon checks the extras for plugin updates in the background. */
  updateChecks(): Promise<PluginUpdateChecks> {
    return this.transport.request("GET", "/settings/plugin-updates");
  }

  setUpdateChecks(enabled: boolean): Promise<PluginUpdateChecks> {
    return this.transport.request("PUT", "/settings/plugin-updates", { enabled });
  }
}

export class McpGroup {
  constructor(private readonly transport: Transport) {}

  /** Install the server again from its repository, keeping the values and choices made here; `values` for the fields
   * its new version asks for. Throws ApiError (409) while the new version needs a value not given yet. */
  updateFromRepository(name: string, values?: Record<string, string>): Promise<McpServerStatus> {
    return this.transport.request("POST", `/mcp/servers/${encodeURIComponent(name)}/update`, values ? { values } : undefined);
  }

  servers(): Promise<McpServerStatus[]> {
    return this.transport.request("GET", "/mcp/servers");
  }

  /** The plugins' counts beside their pages in the sidebar, only those above 0; a `badges` event says when one may have
   * changed, and `next_day_in` when the day's counts start over. */
  badges(): Promise<PluginBadges> {
    return this.transport.request("GET", "/mcp/badges");
  }

  /** What a plugin's page holds, the last used first, for the sidebar; a `page_items` event (`plugin`) says when it may have
   * changed. Throws ApiError (502) when the plugin can't say. */
  pageItems(name: string): Promise<PageItem[]> {
    return this.transport.request("GET", `/mcp/servers/${encodeURIComponent(name)}/page-items`);
  }

  /** Connects once and lists the server's tools, or says it asks to sign in, without saving it.
   * Throws ApiError (400) when it fails. */
  probe(settings: McpServerSettings): Promise<McpProbe> {
    return this.transport.request("POST", "/mcp/probe", settings);
  }

  /** A remote server's sign-in page; the browser comes back to `redirectUri`, the /oauth page.
   * Throws ApiError (400) when the server doesn't ask to sign in or can't be reached. */
  async startSignIn(name: string, redirectUri: string): Promise<string> {
    const path = `/mcp/servers/${encodeURIComponent(name)}/sign-in`;
    return (await this.transport.request<{ url: string }>("POST", path, { redirect_uri: redirectUri })).url;
  }

  /** The provider's sign-in page for a plugin that signs in with the user's own OAuth app (`oauth` in its
   * FoundServer); the browser comes back to `redirect_uri`, the /oauth page. An empty client ID signs in again with
   * the app it signed in with. Throws ApiError (400) when it doesn't sign in or there's no client ID. */
  async startPluginSignIn(name: string, body: PluginSignInStart): Promise<string> {
    const path = `/plugins/${encodeURIComponent(name)}/sign-in`;
    return (await this.transport.request<{ url: string }>("POST", path, body)).url;
  }

  /** An installed plugin's fields with their values; a secret one only says whether it's set. Throws ApiError (400)
   * for a server added by hand. */
  pluginSettings(name: string): Promise<PluginSettings> {
    return this.transport.request("GET", `/plugins/${encodeURIComponent(name)}/settings`);
  }

  /** New values for its fields: one left out keeps its value, and so does a secret one given empty unless it's in
   * `clear`. Its check runs first: throws ApiError (400) with what it says when it refuses them, saving nothing. */
  changePluginSettings(name: string, change: PluginSettingsChange): Promise<PluginSettings> {
    return this.transport.request("PUT", `/plugins/${encodeURIComponent(name)}/settings`, change);
  }

  /** Forgets the plugin's sign-in. */
  signOutPlugin(name: string): Promise<McpServerStatus> {
    return this.transport.request("DELETE", `/plugins/${encodeURIComponent(name)}/sign-in`);
  }

  /** Throws ApiError (400) for invalid settings or a name in use. */
  add(settings: McpServerSettings): Promise<McpServerStatus> {
    return this.transport.request("POST", "/mcp/servers", settings);
  }

  /** Fields left out keep their value. */
  change(name: string, change: McpServerChange): Promise<McpServerStatus> {
    return this.transport.request("PATCH", `/mcp/servers/${encodeURIComponent(name)}`, change);
  }

  /** Its data stays, for installing it again, unless `deleteData`. */
  /** Its data stays unless `deleteData`; what it left kept (its keys) comes back, to ask whether to keep it. */
  async remove(name: string, deleteData = false): Promise<KeptKeys | null> {
    const query = deleteData ? "?delete_data=true" : "";
    const removed: Removed = await this.transport.request("DELETE", `/mcp/servers/${encodeURIComponent(name)}${query}`);
    return removed.kept ?? null;
  }
}

/** MCP servers and skills that keep failing, listed until dismissed or working again, and the health check's new or
 * growing causes, until dismissed. */
export class AlertsGroup {
  constructor(private readonly transport: Transport) {}

  list(): Promise<Alert[]> {
    return this.transport.request("GET", "/alerts");
  }

  async dismiss(area: Alert["area"], name: string): Promise<void> {
    await this.transport.request("POST", `/alerts/${area}/${encodeURIComponent(name)}/dismiss`);
  }
}

/** The daemon's health checks (core/doctor/): the latest report, checking today now, and known noise. */
export class DoctorGroup {
  constructor(private readonly transport: Transport) {}

  get(): Promise<DoctorPage> {
    return this.transport.request("GET", "/doctor");
  }

  /** What a new conversation's context would be made of now, part by part, measured as the health check does. */
  context(): Promise<StartingContext> {
    return this.transport.request("GET", "/doctor/context");
  }

  /** Checks today so far in the background; its report comes with a `doctor` event. */
  check(): Promise<DoctorPage> {
    return this.transport.request("POST", "/doctor/check");
  }

  /** The cause is noise: left out from now on. Throws ApiError (404) for one the latest check didn't find. */
  markKnown(causeId: string): Promise<DoctorPage> {
    return this.transport.request("PUT", `/doctor/known/${encodeURIComponent(causeId)}`);
  }

  /** The cause shows again from the next check. */
  forgetKnown(causeId: string): Promise<DoctorPage> {
    return this.transport.request("DELETE", `/doctor/known/${encodeURIComponent(causeId)}`);
  }
}

/** The setup check (core/setup_check/): whether lo9i is installed and set up to work, each part with a fix. */
export class SetupCheckGroup {
  constructor(private readonly transport: Transport) {}

  /** Asks the model's provider whether the key works, so it takes a moment. */
  run(): Promise<SetupReport> {
    return this.transport.request("GET", "/setup-check");
  }
}

/** The assistant's own initiative (core/proactive/): the morning briefing, the nightly and weekly reviews and their
 * settings, the open loops and the kinds of suggestion muted. A `proactive` event says one changed. */
export class ProactiveGroup {
  constructor(private readonly transport: Transport) {}

  get(): Promise<ProactivePage> {
    return this.transport.request("GET", "/proactive");
  }

  saveSettings(wanted: ProactiveSettings): Promise<ProactivePage> {
    return this.transport.request("PUT", "/proactive/settings", wanted);
  }

  /** Writes the briefing (and sends it) or a review now, in the background, unless it runs already. */
  run(work: ProactiveWork): Promise<ProactivePage> {
    return this.transport.request("POST", `/proactive/run/${work}`);
  }

  /** Done, dismissed or open again; `stopSuggesting` mutes its kind. Throws ApiError (404) for one that isn't there. */
  closeLoop(loopId: string, status: LoopStatus, stopSuggesting = false): Promise<ProactivePage> {
    return this.transport.request("POST", `/proactive/loops/${encodeURIComponent(loopId)}`, {
      status,
      stop_suggesting: stopSuggesting,
    });
  }

  /** Stops (or starts again) suggesting that kind of thing. */
  mute(kind: string, muted = true): Promise<ProactivePage> {
    return this.transport.request("POST", "/proactive/muted", { kind, muted });
  }
}

/** The notifications feed: job results and background work that ended, newest first (core/notifications.py). */
export class NotificationsGroup {
  constructor(private readonly transport: Transport) {}

  /** The `page` of them, or all. */
  list(page?: Page): Promise<Notification[]> {
    return this.transport.request("GET", `/notifications${pageQuery(page)}`);
  }

  async markRead(): Promise<void> {
    await this.transport.request("POST", "/notifications/read");
  }

  async dismiss(id: string): Promise<void> {
    await this.transport.request("DELETE", `/notifications/${encodeURIComponent(id)}`);
  }

  async clear(): Promise<void> {
    await this.transport.request("DELETE", "/notifications");
  }
}

/** Home: its sections with their last results, built by the assistant from the plugins (core/home/). */
export class HomeGroup {
  constructor(private readonly transport: Transport) {}

  get(): Promise<HomePage> {
    return this.transport.request("GET", "/home");
  }

  /** Builds the sections again in the background; unforced, nothing happens while the last refresh is under ten
   * minutes old. Each section's result is announced as a `home` event. */
  refresh(force = false): Promise<HomePage> {
    return this.transport.request("POST", "/home/refresh", { force });
  }

  /** This tab shows Home: the daemon refreshes it now and then until `unwatch`, or until this tab's event stream
   * closes. */
  async watch(): Promise<void> {
    await this.transport.request("PUT", "/home/watch");
  }

  async unwatch(): Promise<void> {
    await this.transport.request("DELETE", "/home/watch");
  }

  /** New and changed sections are built in the background. Throws ApiError (400) for sections that can't be saved. */
  saveSections(sections: HomeSection[]): Promise<HomePage> {
    return this.transport.request("PUT", "/home/sections", { sections });
  }

  /** Back to the built-in sections. */
  resetSections(): Promise<HomePage> {
    return this.transport.request("DELETE", "/home/sections");
  }

  /** The same sections, their cards back in the order and widths they come with. */
  resetLayout(): Promise<HomePage> {
    return this.transport.request("DELETE", "/home/layout");
  }
}

/** Coding agents' tasks running in the background, with their latest steps; and those a conversation started, shown
 * beside it a session per tab (core/agent_tasks/beside.py): a `tasks_beside` event says its sessions changed, an
 * `agent_task_step` event brings each step of their tasks, an `agent_task_context` event that one said how full its
 * agent's context is. */
export class TasksGroup {
  constructor(private readonly transport: Transport) {}

  running(): Promise<RunningTask[]> {
    return this.transport.request("GET", "/agent-tasks/running");
  }

  /** Every conversation's sessions, the newest first, each with the conversation that started it. */
  everywhere(): Promise<TaskSession[]> {
    return this.transport.request("GET", "/agent-tasks/sessions");
  }

  /** The subagents the coding agents of the conversation's sessions sent off themselves (Claude Code's Agent tool),
   * oldest first; every conversation's, newest first, without one. An `agent_task_step` event may change them. */
  subagents(threadId?: string): Promise<AgentSubagent[]> {
    if (threadId === undefined) return this.transport.request("GET", "/agent-tasks/subagents");
    return this.transport.request("GET", `/conversations/${encodeURIComponent(threadId)}/task-subagents`);
  }

  /** The conversation's sessions, oldest first. */
  sessions(threadId: string): Promise<TaskSession[]> {
    return this.transport.request("GET", `/conversations/${encodeURIComponent(threadId)}/tasks`);
  }

  /** Its tasks with their steps. Throws ApiError 404 for one that's gone. */
  session(threadId: string, sessionId: string): Promise<TaskSessionDetails> {
    return this.transport.request("GET", sessionPath(threadId, sessionId));
  }

  /** Writes to the session's agent, with the files attached (it gets where they're saved): between its steps while it
   * works ("taken"), as its next task once the one running ends ("later"), or now ("started"). Throws ApiError 409
   * when its next task can't start. */
  async message(threadId: string, sessionId: string, text: string, files: File[] = []): Promise<TaskMessageSent> {
    const form = new FormData();
    form.append("text", text);
    files.forEach((file) => form.append("files", file, file.name));
    const sent = await this.transport.request<Schemas["TaskMessageSent"]>("POST", `${sessionPath(threadId, sessionId)}/messages`, form);
    return sent.sent;
  }

  /** Throws ApiError 409 when its agent isn't working. */
  stop(threadId: string, sessionId: string): Promise<TaskSession> {
    return this.transport.request("POST", `${sessionPath(threadId, sessionId)}/stop`);
  }

  /** Takes it off the panel. Throws ApiError 409 while its agent works. */
  async remove(threadId: string, sessionId: string): Promise<void> {
    await this.transport.request("DELETE", sessionPath(threadId, sessionId));
  }
}

function sessionPath(threadId: string, sessionId: string): string {
  return `/conversations/${encodeURIComponent(threadId)}/tasks/${encodeURIComponent(sessionId)}`;
}

/** Subagents sent off in the background (core/background_subagents/): `subagents` and `subagent_step` events say when
 * they change. */
export class SubagentsGroup {
  constructor(private readonly transport: Transport) {}

  /** The conversation's, or every one without `threadId`, the newest first. */
  list(threadId = ""): Promise<BackgroundSubagent[]> {
    const query = threadId ? `?${new URLSearchParams({ thread_id: threadId })}` : "";
    return this.transport.request("GET", `/subagents${query}`);
  }

  /** It and its steps. Throws ApiError 404 for one that went. */
  get(id: string): Promise<SubagentDetails> {
    return this.transport.request("GET", `/subagents/${encodeURIComponent(id)}`);
  }

  /** Answers what it waits for; false when it doesn't wait for that any more. */
  async answer(id: string, interruptId: string, decision: Decision): Promise<boolean> {
    const body = { interrupt_id: interruptId, decision };
    const answered = await this.transport.request<Schemas["SubagentAnswered"]>(
      "POST",
      `/subagents/${encodeURIComponent(id)}/answers`,
      body,
    );
    return answered.answered;
  }

  /** Resolves once it stopped. Throws ApiError 409 when it isn't working. */
  stop(id: string): Promise<BackgroundSubagent> {
    return this.transport.request("POST", `/subagents/${encodeURIComponent(id)}/stop`);
  }

  /** One that ended. Throws ApiError 409 while it's still working. */
  async remove(id: string): Promise<void> {
    await this.transport.request("DELETE", `/subagents/${encodeURIComponent(id)}`);
  }
}

export class PageQuestionsGroup {
  constructor(private readonly transport: Transport) {}

  /** The conversation the Ask card of `name`'s page (a plugin's name, or `settings:<tab>`) asks in, null before its first question. */
  async conversation(name: string): Promise<string | null> {
    return (await this.transport.request<Schemas["PageConversation"]>("GET", `${page(name)}/conversation`)).thread_id;
  }

  /** The page's next question starts a new conversation; the one before stays in the list. */
  async startNew(name: string): Promise<void> {
    await this.transport.request("DELETE", `${page(name)}/conversation`);
  }

  /** Sends the question and its files, with what the page says it shows, to the page's conversation (a new one the
   * first time). */
  ask(name: string, text: string, files: File[], context: string): Promise<Schemas["PageQuestionStarted"]> {
    const form = new FormData();
    form.append("text", text);
    form.append("context", context);
    files.forEach((file) => form.append("files", file, file.name));
    return this.transport.request("POST", `${page(name)}/questions`, form);
  }

  /** Answers what the run in the page's conversation waits for, by interrupt id; the run goes on as a new one. */
  answer(threadId: string, decisions: Record<string, Decision>): Promise<Schemas["RunStarted"]> {
    return this.transport.request("POST", `/threads/${encodeURIComponent(threadId)}/approvals`, { channel: "web", decisions });
  }
}

/** How the user laid out the cards of a plugin's page, by the page's `key` for them. */
export class PageCardsGroup {
  constructor(private readonly transport: Transport) {}

  /** Null while the page has its own layout. */
  async load(plugin: string, key: string): Promise<Schemas["PageCard"][] | null> {
    return (await this.transport.request<Schemas["PageCards"]>("GET", cardsOf(plugin, key))).cards;
  }

  /** `cards` are all of them, in order. */
  async save(plugin: string, key: string, cards: CardLayout[]): Promise<void> {
    await this.transport.request("PUT", cardsOf(plugin, key), { cards });
  }

  async reset(plugin: string, key: string): Promise<void> {
    await this.transport.request("DELETE", cardsOf(plugin, key));
  }
}

function cardsOf(plugin: string, key: string): string {
  return `${page(plugin)}/cards/${encodeURIComponent(key)}`;
}

function page(name: string): string {
  return `/pages/${encodeURIComponent(name)}`;
}

/** How the user laid out the cards of Settings' tabs. */
export class SettingsCardsGroup {
  constructor(private readonly transport: Transport) {}

  /** By tab, each with its cards in order; one that isn't there has its own layout. */
  async layouts(): Promise<Record<string, Schemas["PageCard"][]>> {
    return (await this.transport.request<Schemas["SettingsCards"]>("GET", "/settings/cards")).tabs;
  }

  async save(tab: string, cards: CardLayout[]): Promise<void> {
    await this.transport.request("PUT", `/settings/cards/${encodeURIComponent(tab)}`, { cards });
  }

  /** Back to the tab's own. */
  async reset(tab: string): Promise<void> {
    await this.transport.request("DELETE", `/settings/cards/${encodeURIComponent(tab)}`);
  }
}

export class RunsGroup {
  constructor(private readonly transport: Transport) {}

  /** Replies in progress in any conversation; `run` and `run_finished` events tell when this changes. */
  inProgress(): Promise<RunInProgress[]> {
    return this.transport.request("GET", "/runs");
  }
}

export class SkillsGroup {
  constructor(private readonly transport: Transport) {}

  list(): Promise<SkillSummary[]> {
    return this.transport.request("GET", "/skills");
  }

  get(name: string): Promise<Skill> {
    return this.transport.request("GET", `/skills/${encodeURIComponent(name)}`);
  }

  /** Saved skills only: a built-in one is refused. */
  update(name: string, description: string, instructions: string): Promise<Skill> {
    return this.transport.request("PUT", `/skills/${encodeURIComponent(name)}`, { description, instructions });
  }

  /** What it left kept (its private repository's token) comes back, to ask whether to keep it. */
  async delete(name: string): Promise<KeptKeys | null> {
    const removed: Removed = await this.transport.request("DELETE", `/skills/${encodeURIComponent(name)}`);
    return removed.kept ?? null;
  }

  /** Install the skill again from its repository, replacing changes made here. */
  updateInstalled(name: string): Promise<Skill> {
    return this.transport.request("POST", `/skills/${encodeURIComponent(name)}/update`);
  }

  /** Claude Code's and Codex's skills on the daemon's computer, each with whether it was imported or changed since. */
  importable(): Promise<Importables> {
    return this.transport.request("GET", "/skill-imports");
  }

  /** Import the skills picked by id, updating those imported before; each outcome says how it went. */
  importSkills(ids: string[], replace = false): Promise<ImportOutcome[]> {
    return this.transport.request("POST", "/skill-imports", { ids, replace });
  }
}

export class MemoryGroup {
  constructor(private readonly transport: Transport) {}

  /** What the assistant knows about the user: profile sections, facts and recent conversations. */
  snapshot(): Promise<MemorySnapshot> {
    return this.transport.request("GET", "/memory");
  }

  /** The About you step's answers as the profile holds them; `needed` while it has no name. */
  aboutYou(): Promise<AboutYouStatus> {
    return this.transport.request("GET", "/memory/about-you");
  }

  /** Writes the step's answers to the profile; returns the extras' plugins for what the user wants help with. */
  async saveAboutYou(answers: AboutYou): Promise<Suggested[]> {
    const saved: Schemas["AboutYouSaved"] = await this.transport.request("PUT", "/memory/about-you", answers);
    return saved.suggestions;
  }

  /** Replaces one profile section with the user's own list (at most 8 items). */
  setProfileSection(section: string, items: string[]): Promise<MemorySnapshot> {
    return this.transport.request("PUT", `/memory/profile/${encodeURIComponent(section)}`, { items });
  }

  /** The order the apps show the profile's sections in; the system prompt keeps its own. */
  setProfileOrder(sections: string[]): Promise<MemorySnapshot> {
    return this.transport.request("PUT", "/memory/profile-order", { sections });
  }

  /** Every saved fact, newest first. */
  facts(): Promise<Fact[]> {
    return this.transport.request("GET", "/memory/facts");
  }

  /** It gets a new id. Throws ApiError: 404 when it's gone, 400 for empty text. */
  editFact(id: string, text: string): Promise<Fact> {
    return this.transport.request("PUT", `/memory/facts/${encodeURIComponent(id)}`, { text });
  }

  async deleteFact(id: string): Promise<void> {
    await this.transport.request("DELETE", `/memory/facts/${encodeURIComponent(id)}`);
  }

  /** A basic fact is in every conversation's system prompt; the others come in when a message touches them. Throws
   * ApiError: 404 when it's gone, 400 when it's too long to be basic. */
  setFactBasic(id: string, basic: boolean): Promise<Fact> {
    return this.transport.request("PUT", `/memory/facts/${encodeURIComponent(id)}/basic`, { basic });
  }

  /** Every summary of a past conversation, newest first. */
  episodes(): Promise<Episode[]> {
    return this.transport.request("GET", "/memory/episodes");
  }

  /** It gets a new id. Throws ApiError: 404 when it's gone, 400 for empty text. */
  editEpisode(id: string, text: string): Promise<Episode> {
    return this.transport.request("PUT", `/memory/episodes/${encodeURIComponent(id)}`, { text });
  }

  async deleteEpisode(id: string): Promise<void> {
    await this.transport.request("DELETE", `/memory/episodes/${encodeURIComponent(id)}`);
  }
}

export class UsageGroup {
  constructor(private readonly transport: Transport) {}

  /** The last `days` days, or since `since` when given (today's midnight, for today). */
  report(days: number, since?: Date): Promise<UsageReport> {
    return this.transport.request("GET", `/usage?${usagePeriod(days, since)}`);
  }

  /** Tokens and cost of the model calls, grouped every way the report offers. */
  tokens(days: number, since?: Date): Promise<TokenReport> {
    return this.transport.request("GET", `/usage/tokens?${usagePeriod(days, since)}`);
  }

  /** The limits on what model calls spend, in US dollars (null for none), and what was spent today. */
  spending(): Promise<SpendingStatus> {
    return this.transport.request("GET", "/settings/spending-limits");
  }

  /** Throws ApiError 400 for a limit that isn't more than 0. */
  setLimits(limits: SpendingLimits): Promise<SpendingStatus> {
    return this.transport.request("PUT", "/settings/spending-limits", limits);
  }
}

export class SystemGroup {
  constructor(private readonly transport: Transport) {}

  host(): Promise<HostStatus> {
    return this.transport.request("GET", "/system/host");
  }

  startup(): Promise<StartupStatus> {
    return this.transport.request("GET", "/system/startup");
  }

  /** Throws ApiError (400) when macOS refuses or the password dialog is cancelled. */
  enableStartup(): Promise<StartupStatus> {
    return this.transport.request("POST", "/system/startup");
  }

  disableStartup(): Promise<StartupStatus> {
    return this.transport.request("DELETE", "/system/startup");
  }

  /** Installs an out-of-date start at boot again (`outdated`), behind macOS's password dialog; a daemon it started
   * restarts once no run is in progress. */
  reinstallStartup(): Promise<StartupStatus> {
    return this.transport.request("POST", "/system/startup/reinstall");
  }

  /** The daemon restarts once no run is in progress. */
  restart(): Promise<ShutdownStatus> {
    return this.transport.request("POST", "/system/restart");
  }

  /** The daemon stops once no run is in progress. Throws ApiError (409) when its service manager would
   * start it again. */
  stop(): Promise<ShutdownStatus> {
    return this.transport.request("POST", "/system/stop");
  }

  /** The restart or stop waiting for runs to end; `ending` is "" when none is. */
  ending(): Promise<PendingEnding> {
    return this.transport.request("GET", "/system/ending");
  }

  /** The daemon keeps running. Throws ApiError (409) when nothing waits, or it already went ahead. */
  takeBackEnding(): Promise<PendingEnding> {
    return this.transport.request("DELETE", "/system/ending");
  }

  /** Cancels the runs the restart or stop waits for, so it goes ahead; returns how many. Throws ApiError (409)
   * when nothing waits. */
  async endNow(): Promise<number> {
    const cancelled: Schemas["CancelledRuns"] = await this.transport.request("POST", "/system/ending/now");
    return cancelled.cancelled;
  }

  /** The version the daemon runs and, as of the last check, what's new (src/lo9i/daemon/updates.py). */
  updateStatus(): Promise<UpdateStatus> {
    return this.transport.request("GET", "/system/update");
  }

  /** Reaches the repository to see what's new. */
  checkForUpdate(): Promise<UpdateStatus> {
    return this.transport.request("POST", "/system/update/check");
  }

  /** Starts installing what's new; the daemon restarts once it's installed. Throws ApiError (409) when there's
   * nothing to install or it can't be installed there, saying why. */
  update(): Promise<UpdateStatus> {
    return this.transport.request("POST", "/system/update");
  }

  /** lo9i's data, sealed with `password`, to import on another computer (src/lo9i/core/migration/): written on the
   * host, then downloaded once from `url`, which the browser follows itself to save it as it comes. Throws ApiError
   * (400) for a password too short. */
  exportData(password: string): Promise<ExportReady> {
    return this.transport.request("POST", "/system/export", { password });
  }

  /** Stages an export for the daemon's next start, which it restarts for once no run is in progress. Throws
   * ApiError: 409 when lo9i has data here and `replace` is false, 400 for a wrong password or a damaged file. */
  importData(file: File, password: string, replace: boolean): Promise<ImportReport> {
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("password", password);
    form.append("replace", String(replace));
    return this.transport.request("POST", "/system/import", form);
  }

  /** The SSH hosts plugins keep (the hosts plugin's), to move to one. */
  savedHosts(): Promise<SavedHost[]> {
    return this.transport.request("GET", "/system/move/hosts");
  }

  /** Starts moving lo9i to another computer over SSH (src/lo9i/daemon/moves.py); a `move` event says how it goes.
   * Throws ApiError: 409 when one is running, 400 for a plugin's host that can't be read. */
  move(request: MoveRequest): Promise<MoveStatus> {
    return this.transport.request("POST", "/system/move", request);
  }

  /** The move running, or the last one; `state` is "" when there was none. */
  moveStatus(): Promise<MoveStatus> {
    return this.transport.request("GET", "/system/move");
  }

  /** Cancels the move running; what it copied there is deleted. Throws ApiError (409) when none runs. */
  cancelMove(): Promise<MoveStatus> {
    return this.transport.request("DELETE", "/system/move");
  }
}

/** The disk lo9i takes by category, and cleaning what can go without losing anything (src/lo9i/core/disk/). */
export class DiskGroup {
  constructor(private readonly transport: Transport) {}

  /** Walks lo9i's folders and reads its database: takes a few seconds. */
  usage(): Promise<DiskReport> {
    return this.transport.request("GET", "/system/disk");
  }

  /** What cleaning `categories` (every one but the plugins' downloads when empty) would remove now, removing nothing. */
  plan(categories: string[] = []): Promise<CleanPlan> {
    const query = new URLSearchParams(categories.map((name) => ["category", name]));
    return this.transport.request("GET", `/system/disk/clean?${query}`);
  }

  /** Cleans `categories`, or every one but the plugins' downloads when empty, and measures again: of what `plan`
   * lists, only `paths`, those the user was shown. Throws ApiError (400) for a category that isn't one. */
  clean(categories: string[], paths: string[]): Promise<CleanReport> {
    return this.transport.request("POST", "/system/disk/clean", { categories, paths });
  }
}

/** lo9i's processes: the daemon, what it started and the coding agents' workers (src/lo9i/core/processes/). */
export class ProcessesGroup {
  constructor(private readonly transport: Transport) {}

  /** In the tree's order, each row after its parent. */
  tree(): Promise<ProcessTree> {
    return this.transport.request("GET", "/system/processes");
  }

  /** SIGTERM, then SIGKILL for it and what it started after a few seconds. Throws ApiError: 403 for the daemon, 404
   * for a process that isn't lo9i's now (`startedAt`, from the tree, tells a pid reused since apart). */
  kill(pid: number, startedAt: number): Promise<EndedProcess> {
    return this.transport.request("POST", `/system/processes/${pid}/kill`, { started_at: startedAt });
  }
}

/** The approvals lo9i asked the owner for and how each was answered (src/lo9i/core/approval_log/). */
export class ApprovalsGroup {
  constructor(private readonly transport: Transport) {}

  /** The newest first; an `approvals` event says one was asked or answered. */
  list(limit = 50): Promise<Approval[]> {
    return this.transport.request("GET", `/approvals?limit=${limit}`);
  }
}

export class LanguageGroup {
  constructor(private readonly transport: Transport) {}

  /** The language of the apps' own text: auto follows this browser's. */
  get(): Promise<LanguageSetting> {
    return this.transport.request("GET", "/settings/language");
  }

  /** Throws ApiError (400) for an unknown language. */
  set(language: LanguageSetting["language"]): Promise<LanguageSetting> {
    return this.transport.request("PUT", "/settings/language", { language });
  }
}

export class LogsGroup {
  constructor(
    private readonly transport: Transport,
    private readonly following: LogStreams,
  ) {}

  /** The log files (the process output too), levels and components to pick from. */
  options(): Promise<LogOptions> {
    return this.transport.request("GET", "/logs");
  }

  /** The lowest level the daemon records. */
  level(): Promise<LogLevelSetting> {
    return this.transport.request("GET", "/settings/log-level");
  }

  /** Applied at once. Throws ApiError (400) for an unknown level. */
  setLevel(level: string): Promise<LogLevelSetting> {
    return this.transport.request("PUT", "/settings/log-level", { level });
  }

  /** The latest matching entries, oldest first. Throws ApiError (400) for an unknown component, 404 for an unknown file. */
  page(name: string, query: LogQuery): Promise<LogPage> {
    return this.transport.request("GET", `${logPath(name)}?${logParams(query)}`);
  }

  /** A page, then each new matching entry, until `signal` aborts; after the event stream opens again, a new page.
   * They come down the event stream (`DaemonClient.events`), which must be read for them to come. */
  follow(name: string, query: LogQuery, signal: AbortSignal): AsyncGenerator<LogEvent> {
    return this.following.follow(name, query, signal);
  }
}

function usagePeriod(days: number, since: Date | undefined): URLSearchParams {
  const params = new URLSearchParams({ days: String(days) });
  if (since) params.set("since", since.toISOString());
  return params;
}

function logPath(name: string): string {
  return `/logs/${encodeURIComponent(name)}`;
}

function pageQuery(page: Page | undefined, params: Record<string, string> = {}): string {
  const query = new URLSearchParams(params);
  if (page) {
    query.set("offset", String(page.offset));
    query.set("limit", String(page.limit));
  }
  return query.size ? `?${query}` : "";
}

function logParams(query: LogQuery): string {
  const params = new URLSearchParams({ lines: String(query.lines) });
  if (query.level) params.set("level", query.level);
  if (query.component) params.set("component", query.component);
  return params.toString();
}

export class AuthGroup {
  constructor(private readonly transport: Transport) {}

  /** This browser's device. Throws ApiError (401) when it isn't paired. */
  me(): Promise<Me> {
    return this.transport.request("GET", "/auth/me");
  }

  /** Pairs this browser with a code from a trusted client, or the setup code; the daemon sets the token cookie. */
  pair(code: string, name: string): Promise<Device> {
    return this.transport.request("POST", "/auth/pair", { code, name });
  }

  /** Unpairs this browser. */
  async logout(): Promise<void> {
    await this.transport.request("POST", "/auth/logout");
  }

  /** What the browser signs to sign in with a passkey; works before this browser is paired. */
  passkeyOptions(): Promise<PasskeyCeremony> {
    return this.transport.request("POST", "/auth/passkey/options");
  }

  /** Signs this browser in as the passkey's device; the daemon sets the token cookie. */
  signInWithPasskey(ceremony: string, credential: Record<string, unknown>): Promise<Device> {
    return this.transport.request("POST", "/auth/passkey", { ceremony, credential });
  }

  /** How a browser that isn't paired can sign in: the setup code (no device paired yet), an emailed link. */
  ways(): Promise<SignInWays> {
    return this.transport.request("GET", "/auth/sign-in");
  }

  /** Emails a sign-in link for this site when the address is the owner's; the answer is the same either way. */
  async askForLink(email: string): Promise<void> {
    await this.transport.request("POST", "/auth/link", { email });
  }

  /** Pairs this browser with an emailed link's token; the daemon sets the token cookie. */
  signInWithLink(token: string, name: string): Promise<Device> {
    return this.transport.request("POST", "/auth/link/finish", { token, name });
  }
}

export class PasskeysGroup {
  constructor(private readonly transport: Transport) {}

  /** Every device's, most recently used first. */
  list(): Promise<Passkey[]> {
    return this.transport.request("GET", "/passkeys");
  }

  /** What the browser makes a passkey for this browser's device from. */
  options(): Promise<PasskeyCeremony> {
    return this.transport.request("POST", "/passkeys/options");
  }

  add(ceremony: string, credential: Record<string, unknown>): Promise<Passkey> {
    return this.transport.request("POST", "/passkeys", { ceremony, credential });
  }

  async remove(id: string): Promise<void> {
    await this.transport.request("DELETE", `/passkeys/${encodeURIComponent(id)}`);
  }
}

export class DevicesGroup {
  constructor(private readonly transport: Transport) {}

  /** Most recently used first. */
  list(): Promise<Device[]> {
    return this.transport.request("GET", "/devices");
  }

  /** A one-time code to enter on another device, replacing any earlier one. */
  openPairing(): Promise<PairingCode> {
    return this.transport.request("POST", "/devices/pairing");
  }

  async revoke(id: string): Promise<void> {
    await this.transport.request("DELETE", `/devices/${encodeURIComponent(id)}`);
  }
}

export class ClientsGroup {
  constructor(private readonly transport: Transport) {}

  list(): Promise<ConnectedClient[]> {
    return this.transport.request("GET", "/clients");
  }
}

export class DaemonClient {
  readonly conversations: ConversationsGroup;
  readonly files: FilesGroup;
  readonly folders: FoldersGroup;
  readonly identity: IdentityGroup;
  readonly jobs: JobsGroup;
  readonly channels: ChannelsGroup;
  readonly speech: SpeechGroup;
  readonly voiceCalls: VoiceCallsGroup;
  readonly webSearch: WebSearchGroup;
  readonly sandbox: SandboxGroup;
  readonly email: EmailGroup;
  readonly oauth: OAuthGroup;
  readonly model: ModelGroup;
  readonly prompts: PromptsGroup;
  readonly mcp: McpGroup;
  readonly alerts: AlertsGroup;
  readonly doctor: DoctorGroup;
  readonly setupCheck: SetupCheckGroup;
  readonly notifications: NotificationsGroup;
  readonly home: HomeGroup;
  readonly proactive: ProactiveGroup;
  readonly tasks: TasksGroup;
  readonly subagents: SubagentsGroup;
  readonly pageQuestions: PageQuestionsGroup;
  readonly pageCards: PageCardsGroup;
  readonly settingsCards: SettingsCardsGroup;
  readonly runs: RunsGroup;
  readonly repositories: RepositoriesGroup;
  readonly skills: SkillsGroup;
  readonly memory: MemoryGroup;
  readonly usage: UsageGroup;
  readonly system: SystemGroup;
  readonly disk: DiskGroup;
  readonly processes: ProcessesGroup;
  readonly approvals: ApprovalsGroup;
  readonly clients: ClientsGroup;
  readonly auth: AuthGroup;
  readonly devices: DevicesGroup;
  readonly passkeys: PasskeysGroup;
  readonly logs: LogsGroup;
  readonly language: LanguageGroup;

  /** The runs and logs this client follows, over the event stream `transport` reads: a tab's other clients
   * (partClientId) share its own's, since only it reads a stream. */
  constructor(
    private readonly transport: Transport,
    readonly following: RunStreams = new RunStreams(transport),
    readonly followingLogs: LogStreams = new LogStreams(transport),
  ) {
    this.conversations = new ConversationsGroup(transport);
    this.files = new FilesGroup(transport);
    this.folders = new FoldersGroup(transport);
    this.identity = new IdentityGroup(transport);
    this.jobs = new JobsGroup(transport);
    this.channels = new ChannelsGroup(transport);
    this.speech = new SpeechGroup(transport);
    this.voiceCalls = new VoiceCallsGroup(transport);
    this.webSearch = new WebSearchGroup(transport);
    this.sandbox = new SandboxGroup(transport);
    this.email = new EmailGroup(transport);
    this.oauth = new OAuthGroup(transport);
    this.model = new ModelGroup(transport);
    this.prompts = new PromptsGroup(transport);
    this.mcp = new McpGroup(transport);
    this.alerts = new AlertsGroup(transport);
    this.doctor = new DoctorGroup(transport);
    this.setupCheck = new SetupCheckGroup(transport);
    this.notifications = new NotificationsGroup(transport);
    this.home = new HomeGroup(transport);
    this.proactive = new ProactiveGroup(transport);
    this.tasks = new TasksGroup(transport);
    this.subagents = new SubagentsGroup(transport);
    this.pageQuestions = new PageQuestionsGroup(transport);
    this.pageCards = new PageCardsGroup(transport);
    this.settingsCards = new SettingsCardsGroup(transport);
    this.runs = new RunsGroup(transport);
    this.repositories = new RepositoriesGroup(transport);
    this.skills = new SkillsGroup(transport);
    this.memory = new MemoryGroup(transport);
    this.usage = new UsageGroup(transport);
    this.system = new SystemGroup(transport);
    this.disk = new DiskGroup(transport);
    this.processes = new ProcessesGroup(transport);
    this.approvals = new ApprovalsGroup(transport);
    this.clients = new ClientsGroup(transport);
    this.auth = new AuthGroup(transport);
    this.devices = new DevicesGroup(transport);
    this.passkeys = new PasskeysGroup(transport);
    this.logs = new LogsGroup(transport, followingLogs);
    this.language = new LanguageGroup(transport);
  }

  /** How the daemon names this client in the runs it announces. */
  get clientId(): string {
    return this.transport.clientId;
  }

  /** Move this client to the inbox, which routes each message to its conversation, and return its id. */
  async inboxThread(): Promise<string> {
    return (await this.transport.request<Schemas["ThreadCreated"]>("POST", "/threads/inbox")).thread_id;
  }

  /** Move this client to a new conversation, or a new anonymous one. */
  async newThread(anonymous = false): Promise<string> {
    return (await this.transport.request<Schemas["ThreadCreated"]>("POST", "/threads", { anonymous })).thread_id;
  }

  /** Move this client to an earlier conversation. Throws ApiError (404) for one that has no messages. */
  async resumeThread(threadId: string): Promise<void> {
    await this.transport.request("POST", `/conversations/${encodeURIComponent(threadId)}/resume`);
  }

  /** Close this client's conversation without moving to another, as when it's closed in the sidebar. An anonymous one
   * no other client has open is deleted. */
  async leaveThread(): Promise<void> {
    await this.transport.request("POST", "/threads/leave");
  }

  async *send(session: Session, text: string, files: File[], signal: AbortSignal): AsyncGenerator<RunEvent> {
    const form = new FormData();
    form.append("channel", session.channel);
    form.append("text", text);
    files.forEach((file) => form.append("files", file, file.name));
    const run = await this.transport.request<Schemas["RunStarted"]>("POST", `${thread(session)}/messages`, form);
    yield* this.followRun(run.run_id, signal);
  }

  /** Sends a message the inbox sent on (a Dispatched event) in `session`'s conversation, as it was written. Its
   * text, for a coding task its agent, and the quick exchange the inbox carried with it are announced with the run,
   * so other clients show it. */
  async *sendDispatched(session: Session, dispatched: Dispatched, signal: AbortSignal): AsyncGenerator<RunEvent> {
    const body = {
      channel: session.channel,
      text: dispatched.text,
      brief: dispatched.brief ?? "",
      carried: dispatched.carried ?? "",
    };
    const run = await this.transport.request<Schemas["RunStarted"]>(
      "POST",
      `${thread(session)}/dispatched/${encodeURIComponent(dispatched.id)}`,
      body,
    );
    yield* this.followRun(run.run_id, signal);
  }

  /** Asks in the inbox (`session`) where a message it sent on goes instead, the last one when `dispatchId` is empty;
   * a Dispatched event says where it went. */
  async *moveDispatched(session: Session, dispatchId: string, signal: AbortSignal): AsyncGenerator<RunEvent> {
    const body = { channel: session.channel, id: dispatchId };
    const run = await this.transport.request<Schemas["RunStarted"]>("POST", `${thread(session)}/moves`, body);
    yield* this.followRun(run.run_id, signal);
  }

  async *resume(session: Session, decisions: Record<string, Decision>, signal: AbortSignal): AsyncGenerator<RunEvent> {
    const body = { channel: session.channel, decisions };
    const run = await this.transport.request<Schemas["RunStarted"]>("POST", `${thread(session)}/approvals`, body);
    yield* this.followRun(run.run_id, signal);
  }

  /** Stop the conversation's run in progress, whichever channel started it. */
  async cancel(session: Session): Promise<boolean> {
    return (await this.transport.request<Schemas["CancelResult"]>("POST", `${thread(session)}/cancel`)).cancelled;
  }

  /** A run's events from its first, over the event stream (`events`), which must be read for them to come. */
  async *followRun(runId: string, signal: AbortSignal): AsyncGenerator<RunEvent> {
    for await (const batch of this.followRunBatches(runId, signal)) yield* batch;
  }

  /** `followRun`'s events in the batches they arrived in: following a run from its start, its past events come at
   * once, and the chat applies them in one go instead of updating the page for each. */
  followRunBatches(runId: string, signal: AbortSignal): AsyncGenerator<RunEvent[]> {
    return this.following.follow(runId, signal);
  }

  /** Daemon events from now on, for as long as `signal` isn't aborted, resuming after a daemon restart.
   * `onOpen` is called each time the stream opens, after a restart too. The events of the runs and logs this client
   * follows come down it as well, and go to them (`following`, `followingLogs`) instead. */
  async *events(signal: AbortSignal, onOpen?: () => void, onLost?: () => void): AsyncGenerator<BusEvent> {
    const opened = () => {
      onOpen?.();
      this.following.reopened();
      this.followingLogs.reopened();
    };
    for await (const event of resumableEvents(this.transport, "/events", BUS_RECONNECT, signal, "", opened, onLost)) {
      const data = JSON.parse(event.data) as Record<string, unknown>;
      if (this.following.receive(event.event, data) || this.followingLogs.receive(event.event, data)) continue;
      yield { kind: event.event, data };
    }
  }
}

function thread(session: Session): string {
  return `/threads/${encodeURIComponent(session.thread_id)}`;
}

/** The folder panel's listings leave hidden entries out unless asked for them. */
function hiddenQuery(hidden: boolean): string {
  return hidden ? "&hidden=true" : "";
}
