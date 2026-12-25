// What a conversation has in the background (core/agent/background_work.py), as its status bar counts it
// (ui/chat/background/BackgroundButton.svelte) and its side panel lists it (BackgroundPanel.svelte).
import type { BackgroundItem } from "$lib/api/types";
import { t } from "$lib/i18n.svelte";

/** Still at it: working, or waiting for the user's answer. */
export function working(item: BackgroundItem): boolean {
  return item.status === "running" || item.status === "waiting";
}

/** What the status bar says: how many run; with none, how many are scheduled, else how many finished. */
export function summary(items: readonly BackgroundItem[]): string {
  const running = items.filter(working).length;
  if (running) return t("backgroundWork.running", { count: running });
  const scheduled = items.filter((i) => i.status === "scheduled").length;
  if (scheduled) return t("backgroundWork.scheduled", { count: scheduled });
  return t("backgroundWork.finished", { count: items.length });
}

/** Its first line, what its card is named by; a check the assistant gave no words for is only that. */
export function title(item: BackgroundItem): string {
  return item.title.trim().split("\n", 1)[0] || t("backgroundWork.check");
}
