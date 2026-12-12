// When a tool call started, as its card shows it.
import { formatDate } from "../i18n.svelte";

/** The time a call started (`at`, ISO 8601), with its day when that wasn't today, and the whole date and time for its
 * title; null for a call from before that was kept. */
export function callTime(at: string | undefined, now: Date = new Date()): { shown: string; whole: string } | null {
  return timeOf(at, now, "2-digit");
}

/** When a message was written (`at`, ISO 8601), shown under it as "4:47 PM" (with its day when that wasn't today),
 * and the whole date and time for its title; null when that isn't known. */
export function messageTime(at: string | undefined, now: Date = new Date()): { shown: string; whole: string } | null {
  return timeOf(at, now, "numeric");
}

function timeOf(at: string | undefined, now: Date, hour: "numeric" | "2-digit"): { shown: string; whole: string } | null {
  if (!at) return null;
  const started = new Date(at);
  if (Number.isNaN(started.getTime())) return null;
  const today = started.toDateString() === now.toDateString();
  const time: Intl.DateTimeFormatOptions = { hour, minute: "2-digit" };
  const shown = formatDate(started, today ? time : { ...time, day: "numeric", month: "short" });
  return { shown, whole: formatDate(started, { dateStyle: "full", timeStyle: "medium" }) };
}
