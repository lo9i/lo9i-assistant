// What "Open beside" offers on the conversation page: the conversations to show next to the one shown.
import type { Conversation } from "../api/types";
import { newestFirst } from "./order";

/** The conversations whose title holds `query`, newest activity first, but those shown already, the inbox and plugin pages'. */
export function besideChoices(listed: readonly Conversation[], shown: readonly string[], query: string): Conversation[] {
  const words = query.trim().toLowerCase();
  const left = listed.filter((c) => !c.inbox && !c.page && !shown.includes(c.thread_id));
  return left.filter((c) => c.title.toLowerCase().includes(words)).sort(newestFirst);
}
