// What the sidebar lists under Chat: the conversations open in this tab, then every other one with
// something working in it (a reply, a coding task, a background subagent) or waiting for the user's answer, whoever
// started it and wherever (a chat channel). Never the inbox: it isn't a conversation of its own, and Chat's page opens
// it. Nor a plugin page's, even open here: its Ask card shows it (docs/ask-card.md).
import type { Conversation } from "../api/types";
import { untitled } from "./anonymous";
import type { OpenChatsSnapshot } from "./openChats";

export type OpenItem = {
  // The open conversation's key; null for one working or waiting elsewhere that isn't open here.
  key: string | null;
  threadId: string;
  title: string;
  // The one shown.
  active: boolean;
  running: boolean;
  // A question or approval waits for the user.
  waiting: boolean;
};

/** `working` are the conversations with a reply or a task running anywhere; `asking` those where something besides
 * their own run waits for the user (a background subagent). One whose run does is marked in its record: that run
 * ended, so it isn't among those running. */
export function openList(
  open: Pick<OpenChatsSnapshot, "chats" | "activeKey">,
  conversations: Conversation[],
  working: string[],
  asking: string[] = [],
): OpenItem[] {
  const busy = new Set(working);
  const waiting = new Set([...asking, ...conversations.filter((c) => c.waiting).map((c) => c.thread_id)]);
  const titled = (threadId: string) => conversations.find((c) => c.thread_id === threadId)?.title || untitled(threadId);
  const inbox = [...open.chats.map((c) => c.state.inboxId), ...conversations.filter((c) => c.inbox).map((c) => c.thread_id)];
  const unlisted = new Set([...inbox, ...conversations.filter((c) => c.page).map((c) => c.thread_id)]);
  const opened = open.chats
    .filter(({ state }) => !unlisted.has(state.threadId))
    .map(({ key, state }) => ({
      key,
      threadId: state.threadId,
      title: titled(state.threadId),
      active: key === open.activeKey,
      running: state.busy || state.mirroring || busy.has(state.threadId),
      waiting: state.approval !== null || waiting.has(state.threadId),
    }));
  const elsewhere = conversations
    .filter(
      (c) =>
        (busy.has(c.thread_id) || waiting.has(c.thread_id)) &&
        !unlisted.has(c.thread_id) &&
        !opened.some((o) => o.threadId === c.thread_id),
    )
    .map((c) => ({
      key: null,
      threadId: c.thread_id,
      title: titled(c.thread_id),
      active: false,
      running: busy.has(c.thread_id),
      waiting: waiting.has(c.thread_id),
    }));
  return [...opened, ...elsewhere];
}
