// A browser notification about a conversation the user isn't looking at (the page behind, or another conversation
// in front; `noticeWanted`), from bus events every tab gets: a reply, when its run ends (`run_finished`, src/lo9i/daemon/runs.py), and anything that waits for the user's
// answer (an approval, a question, a form, a plugin to install) as it's asked (`asking`, src/lo9i/core/asking.py):
// in a run of any conversation, a scheduled job's run, a background subagent, or a paired device's request to run
// code here, which the owner approves on a chat channel. Every run's, whatever started it (a
// message from any app or chat channel, a follow-up check, a background task's end, a scheduled job, whose in-page
// toast doesn't show while the page is behind).
import type { Asking, RunFinished } from "./api/types";
import { askTitle } from "./chat/asked";
import { withoutMarkers } from "./chat/choices";
import { t } from "./i18n.svelte";

/** Characters of the reply a notification shows. */
export const BODY_LENGTH = 120;

/** The browser's permission for notifications, or none where it has no Notifications API. */
export type Permission = NotificationPermission | "unsupported";

/** The bar offering to enable notifications shows while they're on here and the browser hasn't decided: never once
 * granted or denied (Settings' card says when they're blocked), nor where the browser can't show them. */
export function notificationsBarShown(on: boolean, permission: Permission): boolean {
  return on && permission === "default";
}

/** Whether a notice about `threadId` shows: always while the page is behind (hidden, or its window not focused);
 * in front, unless its conversation is in view (`inView`: shown in Chat, or in an open quick panel). One that no
 * conversation asks (a paired device's request) always shows. */
export function noticeWanted(threadId: string | null | undefined, pageBehind: boolean, inView: readonly string[]): boolean {
  return pageBehind || !threadId || !inView.includes(threadId);
}

export type ReplyNotice = { title: string; body: string; tag: string };

/** What to show for `run`'s end, titled `title`; null when it isn't told: a run the user stopped, one that ended
 * with nothing to say, or one that stopped to wait for the user, told already as it asked (`askingNotice`). */
export function replyNotice(run: RunFinished, title: string): ReplyNotice | null {
  if (run.status === "cancelled" || run.waiting) return null;
  const body = plainText(run.opening ?? run.reply) || (run.status === "failed" ? t("replyNotices.failed") : "");
  if (!body) return null;
  return { title, body: shortened(body), tag: tagOf(run.thread_id) };
}

/** What to show for something that waits for the user's answer, titled `title` (the conversation's, by default):
 * what it asks, as its dialog's title says it, where a chat channel is the only place to answer it, and the command
 * an approval is for. A scheduled job's is titled with the job, and a paired device's request to run code here,
 * which no conversation asks, with the device. */
export function askingNotice(asked: Asking, title: string): ReplyNotice {
  const asks = askTitle(asked.request);
  const where = asked.chat_only ? t("replyNotices.onChat") : "";
  const command = asked.request.kind ? "" : plainText(String(asked.request.command ?? ""));
  const body = [asks, where, command].filter(Boolean).join("\n");
  const tag = asked.thread_id ? tagOf(asked.thread_id) : `lo9i-asking-${asked.interrupt_id}`;
  return { title: askedBy(asked) || title, body: shortened(body), tag };
}

function askedBy(asked: Asking): string {
  if (asked.job) return t("replyNotices.job", { name: asked.job });
  return asked.device ? t("replyNotices.device", { device: asked.device }) : "";
}

/** One per conversation: a later notice there replaces the one before instead of piling up. */
function tagOf(threadId: string): string {
  return `lo9i-reply-${threadId}`;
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
