// How the apps' lists of the conversations' files (the Files page, a conversation's Attachments) say what each one is.
import type { UploadedFile } from "$lib/api/types";
import { formatDate, formatNumber, t } from "$lib/i18n.svelte";

/** Who it came from: the user, or the tool that brought it (an MCP tool as "server: tool"). */
export function source(f: UploadedFile): string {
  const [, server, tool] = f.tool.match(/^mcp__(.+?)__(.+)$/) ?? [];
  return server ? `${server}: ${tool}` : f.tool || t("files.you");
}

export function when(iso: string): string {
  return formatDate(iso, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function size(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const one = (n: number) => formatNumber(n, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  if (bytes < 1024 * 1024) return `${one(bytes / 1024)} KB`;
  return `${one(bytes / (1024 * 1024))} MB`;
}
