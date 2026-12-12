// A browser notification for a reply, or for a question or approval that waits for the user, that ends while the
// page is behind (hidden, or its window not focused): from the `run_finished` bus event every tab gets
// (src/lo9i/daemon/runs.py). Only replies to the web app's own messages (channel `web`): the user is elsewhere
// for the others (a chat channel, the terminal app, a call), and a scheduled job's run has its own toast.
import type { RunFinished } from "./api/types";
import { withoutMarkers } from "./chat/choices";
import { t } from "./i18n.svelte";

/** Characters of the reply a notification shows. */
export const BODY_LENGTH = 120;

const WEB = "web";

export type ReplyNotice = { title: string; body: string; tag: string };

/** What to show for `run`'s end, titled `title`; null when it isn't told: another channel, a run the user stopped,
 * or one that ended with nothing to say. */
export function replyNotice(run: RunFinished, title: string): ReplyNotice | null {
  if (run.channel !== WEB || run.status === "cancelled") return null;
  const said = plainText(run.opening ?? run.reply);
  const body = said || (run.waiting ? t("replyNotices.waiting") : run.status === "failed" ? t("replyNotices.failed") : "");
  if (!body) return null;
  // One per conversation: a later reply there replaces the one before instead of piling up.
  return { title, body: shortened(body), tag: `lo9i-reply-${run.thread_id}` };
}

/** `markdown` as plain text on one line: no choices marker, HTML, links' addresses, code fences or emphasis. */
export function plainText(markdown: string): string {
  return withoutMarkers(markdown)
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/```[^\n]*\n?/g, "")
    .replace(/<[^>]+>/g, "")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)/gm, "")
    .replace(/(\*\*|__|\*|_|~~|`)(?=\S)([\s\S]*?\S)\1/g, "$2")
    .replace(/&nbsp;/g, " ")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();
}

function shortened(text: string): string {
  return text.length > BODY_LENGTH ? `${text.slice(0, BODY_LENGTH - 1).trimEnd()}…` : text;
}
