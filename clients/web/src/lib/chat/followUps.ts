// The checks the assistant scheduled for itself in a conversation (core/conversation/checks.py), as the line above
// the message box shows them.
import { local } from "$lib/jobs";

/** When a check runs, in this browser's time zone: "17:35" today, "Sat 03 Oct 17:35" on another day. */
export function checkTime(dueAt: string, now = new Date(), timezone = Intl.DateTimeFormat().resolvedOptions().timeZone): string {
  const due = new Date(dueAt);
  const day = (d: Date) => d.toLocaleDateString("en-CA", { timeZone: timezone });
  if (day(due) !== day(now)) return local(dueAt, timezone);
  return due.toLocaleTimeString("en-GB", { timeZone: timezone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
}
