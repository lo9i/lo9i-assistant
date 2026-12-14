import type { Approval } from "$lib/api/types";
import type { Key } from "$lib/i18n.svelte";

/** The pill a status shows with: red only for a rejection, amber for one nobody answered, an accent while it waits,
 * and none for the rest, which are how approvals normally end. */
export function statusTone(status: Approval["status"]): "danger" | "warn" | "accent" | "" {
  if (status === "denied") return "danger";
  if (status === "expired") return "warn";
  if (status === "pending") return "accent";
  return "";
}

export function statusKey(status: Approval["status"]): Key {
  return `approvalsCard.statuses.${status}` as Key;
}

export function sourceKey(kind: Approval["source"]["kind"]): Key {
  return `approvalsCard.sources.${kind}` as Key;
}

/** The conversation a row opens, when it has one Chat can show: never the inbox. */
export function openable(approval: Approval, inboxId: string | null): string {
  const thread = approval.source.thread_id;
  return thread && thread !== inboxId ? thread : "";
}
