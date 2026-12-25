// Anonymous conversations (core/anonymous.py): nothing in one is remembered, and closing it, or leaving it idle, deletes
// it. Its id says it's one, from before its first message on.
import { t } from "../i18n.svelte";

const ID = /:anon-[0-9a-f]{12}$/;

export function isAnonymous(threadId: string): boolean {
  return ID.test(threadId);
}

/** What a conversation with no title yet is called. */
export function untitled(threadId: string): string {
  return t(isAnonymous(threadId) ? "anonymous.title" : "nav.newConversation");
}
