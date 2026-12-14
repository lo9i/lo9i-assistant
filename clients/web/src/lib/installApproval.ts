// A paired device's install of a plugin that runs code here waits for the owner's approval on a chat channel
// (src/lo9i/core/mcp/owner_approval.py), told to every app as an `asking` event while the install request waits.
// The install dialog shows that it waits there, instead of only "Installing…" for up to an hour.
import type { Asking } from "./api/types";

/** Whether `asked` is the owner's approval of installing any of `names`: a device's request, answered only on a chat
 * channel, whose lines are `<name>: <what it runs>` (owner_approval.repository_install). */
export function asksOwnerToInstall(asked: Asking, names: readonly string[]): boolean {
  if (!asked.device || !asked.chat_only || asked.thread_id) return false;
  const lines = String(asked.request.command ?? "").split("\n");
  return lines.some((line) => names.includes(line.split(":")[0].trim()));
}
