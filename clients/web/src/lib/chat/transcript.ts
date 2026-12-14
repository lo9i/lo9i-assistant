// What the chat shows: past messages, then each run's events as they arrive (like
// clients/terminal/src/lo9i_terminal/tui/turn.py). Pure functions, so the rules are testable without a page.
import type { RunEvent, ShownCall, ShownMessage, SubagentStatus } from "../api/types";
import { withoutMarkers } from "./choices";

/** A live voice call's message (core/voice/): what the user or the voice "said" in it, or what the voice "asked" the
 * assistant. */
export type CallPart = "said" | "asked";

// A message's `at`: when it was written (ISO 8601), shown under it; none when that isn't known (kept from before).
export type ChatItem =
  // `messageId`: its id in the conversation, from history, to read it as the model received it.
  | {
      kind: "user";
      id: number;
      text: string;
      files: string[];
      channel?: string;
      note?: UserNote;
      voice?: CallPart;
      messageId?: string;
      at?: string;
    }
  // A coding task the assistant wrote for the agent (`agent`) it handed the conversation to: not the user's.
  | { kind: "brief"; id: number; text: string; agent: string }
  // `dispatchId`: the inbox's record of a message it sent on, which can be moved.
  | { kind: "assistant"; id: number; text: string; dispatchId?: string; voice?: CallPart; at?: string }
  | { kind: "thinking"; id: number; text: string; at?: string }
  // A quick exchange the inbox carried to this conversation, as Markdown, before the message that followed it up.
  | { kind: "carried"; id: number; text: string }
  // Background work that ended, which the assistant followed up on without a message from the user.
  | { kind: "notice"; id: number; text: string }
  // The user changed the conversation's model to `name`: it got a summary of the messages before instead of them.
  | { kind: "model"; id: number; name: string }
  // An update installs: what the user sent is kept, and runs once lo9i is back (`heldId`, as its run says).
  | { kind: "held"; id: number; heldId: string }
  | ToolItem
  | { kind: "transcript"; id: number; text: string; language: string }
  | { kind: "error"; id: number; message: string }
  | { kind: "stopped"; id: number };

export type ToolState = "running" | "done" | "cancelled";

/** The messages a handed-off agent hadn't got to when its run was stopped or failed, sent to it again as the next
 * message. Beside a conversation (chat/codingTasks.ts), a message the user sent a coding agent: still waiting for it
 * to get to it, not taken before its task ended (so it went on as the next one), or kept to go as the next task once
 * the one running ends. */
export type UserNote = "resent" | "waiting" | "untaken" | "later";

/** A message the user sent a handed-off agent while it worked, waiting for it to get to it (`messageId`, its id in the
 * task's inbox). It shows in the queue above the message box, not in the chat, until the agent takes it. */
export type Waiting = { messageId: string; text: string; files: string[] };

/** A tool call, started `at` (ISO 8601; none for one from before that was kept). A delegate call's subagent reports
 * its own calls as `steps`, and how it's doing as `subagent` (its status line). One from history that's `partial`
 * shows its arguments on one line and the start of its output: the whole call loads by `callId` when opened. */
export type ToolItem = ToolStep & {
  kind: "tool";
  id: number;
  callId?: string;
  partial?: boolean;
  steps?: ToolStep[];
  subagent?: SubagentStatus;
};

/** One from history that's `partial` shows the start of its arguments and output: it loads whole by its call's
 * `callId` and its place when opened. `at`: when it started (ISO 8601), when known. `callId`: live, the call's own id,
 * which an approval it waits for names (`request.call_id`). `denied`: the user rejected it when it asked. */
export type ToolStep = {
  name: string;
  args?: Record<string, unknown>;
  output?: string;
  state: ToolState;
  partial?: boolean;
  at?: string;
  callId?: string;
  denied?: boolean;
};

export type Transcript = {
  items: ChatItem[];
  nextId: number;
  // The assistant message still receiving text in the current run.
  streaming: number | null;
  // Tool results carry only the tool name, so they are matched to calls in order.
  pending: Record<string, number[]>;
  // What the user sent the agent that it hasn't got to yet, oldest first.
  waiting: Waiting[];
};

export const empty: Transcript = { items: [], nextId: 1, streaming: null, pending: {}, waiting: [] };

export function fromHistory(messages: ShownMessage[]): Transcript {
  return messages.reduce(addShownHeld, empty);
}

/** What the user sent while an update installed shows with the note it showed with when it was sent, so its run,
 * once it starts, doesn't show it again (`showedHeld`). */
function addShownHeld(t: Transcript, message: ShownMessage): Transcript {
  const shown = addShown(t, message);
  return message.held ? add(shown, { kind: "held", heldId: message.held }) : shown;
}

/** The latest answer: assistant text after the last message or tool call, for reading aloud, without the answer
 * buttons' marker. */
export function finalReply(t: Transcript): string {
  const last = t.items.findLastIndex((item) => item.kind !== "assistant");
  return withoutMarkers(
    t.items
      .slice(last + 1)
      .map((item) => (item.kind === "assistant" ? item.text : ""))
      .join(""),
  ).trim();
}

/** What a follow-up the assistant runs on its own follows up on (background work that ended), where the user's
 * message would be, as history shows it. */
export function addNotice(t: Transcript, text: string): Transcript {
  return add({ ...t, streaming: null }, { kind: "notice", text });
}

/** A quick exchange the inbox carried here, shown before the message that followed it up. */
export function addCarried(t: Transcript, text: string): Transcript {
  return add({ ...t, streaming: null }, { kind: "carried", text });
}

export function addUser(t: Transcript, text: string, files: string[], channel?: string, note?: UserNote): Transcript {
  return add({ ...t, streaming: null }, { kind: "user", text, files, channel, ...(note ? { note } : {}), ...now() });
}

/** A coding task the assistant wrote for `agent`, sent where the user's message would be. */
export function addBrief(t: Transcript, text: string, agent: string): Transcript {
  return add({ ...t, streaming: null }, { kind: "brief", text, agent });
}

/** Whether this transcript showed what the user sent when it was kept for after an update (`heldId`): its run then
 * doesn't show it again. */
export function showedHeld(t: Transcript, heldId: string | undefined): boolean {
  return heldId !== undefined && t.items.some((item) => item.kind === "held" && item.heldId === heldId);
}

/** What the user sent while an update installed (`heldId`), moved to the end as its run starts, without its note: it
 * shows after the replies of the runs kept before it, whichever order the page showed them in. */
export function startedHeld(t: Transcript, heldId: string): Transcript {
  const note = t.items.findIndex((item) => item.kind === "held" && item.heldId === heldId);
  if (note < 0) return t;
  const user = t.items.findLastIndex((item, at) => at < note && item.kind === "user");
  const from = user < 0 ? note : user;
  const items = [...t.items.slice(0, from), ...t.items.slice(note + 1), ...t.items.slice(from, note)];
  return { ...t, items, streaming: null };
}

/** Only what the user wrote is pinned over the thread as what the reply below answers: never a brief. */
export function pinnable(item: ChatItem): item is Extract<ChatItem, { kind: "user" }> {
  return item.kind === "user";
}

/** Adds one run event. ApprovalRequired isn't shown here; the page asks for a decision. */
export function apply(t: Transcript, event: RunEvent): Transcript {
  if (event.type === "TextDelta") return addText(t, event.text);
  const ended = { ...t, streaming: null };
  switch (event.type) {
    case "ToolStarted":
      if (event.within)
        return stepStarted(ended, event.within, {
          name: event.name,
          args: event.args,
          state: "running",
          ...(event.id ? { callId: event.id } : {}),
          ...at(event.at),
        });
      return toolStarted(ended, event.name, event.args, event.id, event.at);
    case "ToolFinished":
      if (event.within) return stepFinished(ended, event.within, event.name, event.output);
      return toolFinished(ended, event.name, event.output);
    case "SubagentProgress": {
      const { steps, max_steps, context_tokens, context_limit, started_at } = event;
      const subagent = { steps, max_steps, context_tokens, context_limit, started_at, ended_at: "" };
      return updateCallItem(ended, event.within, (item) => ({ ...item, subagent }));
    }
    case "Thinking":
      return addThinking(ended, event.text, event.at);
    case "UserSaid":
      return event.waiting ? waitFor(ended, event) : add(ended, { kind: "user", text: event.text, files: event.files ?? [], ...now() });
    case "UserTaken":
      return taken(ended, event.id);
    case "UserWithdrawn":
      return { ...ended, waiting: ended.waiting.filter((w) => w.messageId !== event.id) };
    case "Transcribed":
      return add(ended, { kind: "transcript", text: event.text, language: event.language });
    case "Dispatched":
      // As the inbox records it (core/conversation/dispatch_nodes.py), so history reads the same.
      return add(ended, { kind: "assistant", text: event.line, dispatchId: event.id, ...now() });
    case "Held":
      return add(ended, { kind: "held", heldId: event.id });
    case "Error":
      return add(notTaken(ended), { kind: "error", message: event.message });
    case "Cancelled":
      return cancelled(notTaken(ended));
    default:
      return ended;
  }
}

/** A call's one argument when it's text or a number (a command, a file), shown next to its name. Its `purpose` says
 * what it's for, not what it does, so a bash call shows its command alone (src/lo9i/core/conversation/display.py). */
export function inlineArg(args?: Record<string, unknown>): string | undefined {
  const values = Object.entries(args ?? {})
    .filter(([name]) => name !== "purpose")
    .map(([, value]) => value);
  const [value] = values;
  return values.length === 1 && (typeof value === "string" || typeof value === "number") ? String(value) : undefined;
}

/** A run's events ended. Its tool calls stay pending: after approvals, the resumed run reports them. */
/** A tool call is running: its card shows that the reply is in progress. */
export function toolRunning(t: Transcript): boolean {
  return t.items.some((item) => item.kind === "tool" && item.state === "running");
}

export function endText(t: Transcript): Transcript {
  return { ...t, streaming: null };
}

/** The turn ended, or the page stopped showing it: what the agent hadn't got to is no longer shown as waiting. */
export function endRun(t: Transcript): Transcript {
  return { ...t, streaming: null, pending: {}, waiting: [] };
}

type NewItem = ChatItem extends infer I ? (I extends ChatItem ? Omit<I, "id"> : never) : never;

function add(t: Transcript, item: NewItem): Transcript {
  return { ...t, items: [...t.items, { ...item, id: t.nextId } as ChatItem], nextId: t.nextId + 1 };
}

function addShown(t: Transcript, message: ShownMessage): Transcript {
  if (message.role === "user" && message.untaken) return t;
  if (message.role === "user")
    return add(t, {
      kind: "user",
      ...splitAttachments(message.text),
      ...shownNote(message),
      ...inCall(message),
      ...(message.message_id ? { messageId: message.message_id } : {}),
      ...at(message.at),
    });
  if (message.role === "brief") return add(t, { kind: "brief", text: message.text, agent: message.agent });
  if (message.role === "thinking") return add(t, { kind: "thinking", text: message.text, ...at(message.at) });
  if (message.role === "carried") return add(t, { kind: "carried", text: message.text });
  if (message.role === "notice") return add(t, { kind: "notice", text: message.text });
  if (message.role === "model") return add(t, { kind: "model", name: message.text });
  // A run that failed: what it ended with, as it showed live.
  if (message.role === "error") return add(t, { kind: "error", message: message.text });
  if (message.role === "tool") return add(t, shownTool(message));
  return add(t, {
    kind: "assistant",
    text: message.text,
    dispatchId: message.dispatch_id || undefined,
    ...inCall(message),
    ...at(message.at),
  });
}

function inCall(message: ShownMessage): { voice?: CallPart } {
  return message.voice === "said" || message.voice === "asked" ? { voice: message.voice } : {};
}

/** A handed-off agent's tool call comes with what it was about and its output, a delegate call with its task,
 * the subagent's steps and its answer, as they were shown live. Any other call comes with its arguments on one
 * line and the start of its output, `partial` when the whole call is worth loading (`withWhole`). */
function shownTool(message: ShownMessage): Omit<ToolItem, "id"> {
  const args = message.detail ? { detail: message.detail } : undefined;
  const steps = message.steps?.map((s): ToolStep => ({
    name: s.name,
    args: s.args,
    output: s.output,
    state: "done",
    ...(s.partial ? { partial: true } : {}),
    ...at(s.at),
  }));
  const item = { kind: "tool" as const, name: message.text, args, output: message.output || undefined, state: "done" as const };
  const call = {
    ...item,
    ...(message.call_id ? { callId: message.call_id } : {}),
    ...(message.partial ? { partial: true } : {}),
    ...at(message.at),
    ...(message.subagent ? { subagent: message.subagent } : {}),
    ...(message.denied ? { denied: true } : {}),
  };
  return steps?.length ? { ...call, steps } : call;
}

/** The user rejected the approval the call `callId` asked for (a call of the reply's, or a step inside one). */
export function denied(t: Transcript, callId: string): Transcript {
  const mark = <S extends ToolStep>(step: S): S => (step.callId === callId ? { ...step, denied: true } : step);
  const items = t.items.map((item) =>
    item.kind === "tool" ? { ...mark(item), ...(item.steps ? { steps: item.steps.map(mark) } : {}) } : item,
  );
  return { ...t, items };
}

/** When a call started, for the thread to show it with; nothing when that isn't known. */
export function at(when: string | undefined): { at?: string } {
  return when ? { at: when } : {};
}

/** Now, for what the page shows as it happens. */
function now(): { at: string } {
  return { at: new Date().toISOString() };
}

/** A call from history with all its arguments and its whole output, loaded when it was opened. */
export function withWhole(item: ToolItem, call: ShownCall): ToolItem {
  return { ...item, args: call.args, output: call.output || undefined, partial: false };
}

/** A step from history with all its arguments and its whole output, loaded when it was opened. */
export function withWholeStep(step: ToolStep, call: ShownCall): ToolStep {
  return { ...step, args: call.args, output: call.output || undefined, partial: false };
}

/** Thinking streams: an event right after another continues it. */
function addThinking(t: Transcript, text: string, when?: string): Transcript {
  const last = t.items.at(-1);
  if (last?.kind !== "thinking") return add(t, { kind: "thinking", text, ...at(when) });
  return update(t, last.id, (item) => (item.kind === "thinking" ? { ...item, text: item.text + text } : item));
}

function addText(t: Transcript, text: string): Transcript {
  if (t.streaming === null) {
    const started = add(t, { kind: "assistant", text, ...now() });
    return { ...started, streaming: t.nextId };
  }
  // Its time is when it ended, as history keeps it (when the model answered).
  return update(t, t.streaming, (item) => (item.kind === "assistant" ? { ...item, text: item.text + text, ...now() } : item));
}

function toolStarted(t: Transcript, name: string, args: Record<string, unknown>, callId?: string, at?: string): Transcript {
  const pending = { ...t.pending, [name]: [...(t.pending[name] ?? []), t.nextId] };
  return add({ ...t, pending }, { kind: "tool", name, args, callId, state: "running", ...(at ? { at } : {}) });
}

function stepStarted(t: Transcript, within: string, step: ToolStep): Transcript {
  return updateCall(t, within, (steps) => [...steps, step]);
}

/** Results carry only the tool name, so they finish the call's first running step of that name. */
function stepFinished(t: Transcript, within: string, name: string, output: string): Transcript {
  return updateCall(t, within, (steps) => {
    const index = steps.findIndex((s) => s.name === name && s.state === "running");
    return steps.map((s, i) => (i === index ? { ...s, output, state: "done" } : s));
  });
}

function updateCall(t: Transcript, callId: string, change: (steps: ToolStep[]) => ToolStep[]): Transcript {
  return updateCallItem(t, callId, (item) => ({ ...item, steps: change(item.steps ?? []) }));
}

function updateCallItem(t: Transcript, callId: string, change: (item: ToolItem) => ToolItem): Transcript {
  const items = t.items.map((item) => (item.kind === "tool" && item.callId === callId ? change(item) : item));
  return { ...t, items };
}

function toolFinished(t: Transcript, name: string, output: string): Transcript {
  const [id, ...rest] = t.pending[name] ?? [];
  if (id === undefined) return t;
  const finished = update(t, id, (item) => (item.kind === "tool" ? { ...endSubagent(item), output, state: "done" } : item));
  return { ...finished, pending: { ...t.pending, [name]: rest } };
}

/** A delegate call that ended: its subagent's time stops where the page saw it end, as history keeps it. */
function endSubagent(item: ToolItem): ToolItem {
  if (!item.subagent || item.subagent.ended_at) return item;
  return { ...item, subagent: { ...item.subagent, ended_at: new Date().toISOString() } };
}

function shownNote(message: ShownMessage): { note?: UserNote } {
  return message.resent ? { note: "resent" } : {};
}

function waitFor(t: Transcript, said: Extract<RunEvent, { type: "UserSaid" }>): Transcript {
  return { ...t, waiting: [...t.waiting, { messageId: said.id ?? "", text: said.text, files: said.files ?? [] }] };
}

/** The agent got to a message that waited: it leaves the queue and shows in the chat, where the agent took it. */
function taken(t: Transcript, messageId: string): Transcript {
  const message = t.waiting.find((w) => w.messageId === messageId);
  if (!message) return t;
  const rest = { ...t, waiting: t.waiting.filter((w) => w !== message) };
  return add(rest, { kind: "user", text: message.text, files: message.files, ...now() });
}

/** The run ended before the agent got to the messages still waiting: they go to it as the next message, so they leave
 * the queue. */
function notTaken(t: Transcript): Transcript {
  return { ...t, waiting: [] };
}

function cancelled(t: Transcript): Transcript {
  const running = new Set(Object.values(t.pending).flat());
  const items = t.items.map((item) => (item.kind === "tool" && running.has(item.id) ? cancelCall(item) : item));
  return add({ ...t, items, pending: {} }, { kind: "stopped" });
}

function cancelCall(item: ToolItem): ToolItem {
  const steps = item.steps?.map((s) => (s.state === "running" ? { ...s, state: "cancelled" as const } : s));
  return { ...endSubagent(item), steps, state: "cancelled" };
}

function update(t: Transcript, id: number, change: (item: ChatItem) => ChatItem): Transcript {
  return { ...t, items: t.items.map((item) => (item.id === id ? change(item) : item)) };
}

/** History keeps a message's files as "[attachment name]" lines; pulls them out so they show as files. */
export function splitAttachments(text: string): { text: string; files: string[] } {
  const files: string[] = [];
  const rest = text
    .split("\n")
    .filter((line) => {
      const m = /^\[attachment (.+)\]$/.exec(line.trim());
      if (m) files.push(m[1]);
      return !m;
    })
    .join("\n");
  return { text: rest.trim(), files };
}
