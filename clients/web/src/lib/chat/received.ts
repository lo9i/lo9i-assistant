import type { ShownMessage } from "$lib/api/types";
import type { ChatItem } from "./transcript";

type UserItem = Extract<ChatItem, { kind: "user" }>;

/** Whether the model got the message as the user's: not a line of a voice call, nor one a handed-off agent hasn't
 * taken. */
export function wasReceived(item: UserItem): boolean {
  return item.voice !== "said" && !item.note;
}

/** The id of the user's message `item` in the conversation's history: its own, from history; else, for one shown
 * live, the history's user message at the same place from the end, as both end with the messages sent last. Found
 * among `items` by its id, never as the same object: the page may hold a copy of it (a proxy of Svelte's state).
 * null when history doesn't hold it yet, or the chat no longer shows it. */
export function messageIdOf(items: ChatItem[], item: UserItem, history: ShownMessage[]): string | null {
  if (item.messageId) return item.messageId;
  const shown = items.filter((i) => i.kind === "user");
  const place = shown.findIndex((i) => i.id === item.id);
  if (place < 0) return null;
  const fromEnd = shown.length - 1 - place;
  const users = history.filter((m) => m.role === "user" && !m.untaken);
  return users[users.length - 1 - fromEnd]?.message_id || null;
}
