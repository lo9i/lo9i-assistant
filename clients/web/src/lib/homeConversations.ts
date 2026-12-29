// Home's Conversations card (core/home/conversations.py): the most recent conversations.
import type { Conversation } from "./api/types";
import { newestFirst } from "./chat/order";

/** The conversations shown. */
export const RECENT = 5;

/** The most recent ones, newest first, never the inbox, an archived one, an anonymous one nor a plugin page's. */
export function homeConversations(listed: readonly Conversation[]): Conversation[] {
  return listed
    .filter((c) => !c.inbox && !c.archived && !c.anonymous && !c.page)
    .sort(newestFirst)
    .slice(0, RECENT);
}
