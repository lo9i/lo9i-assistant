// How the apps' lists of the conversations' files (the Files page, a conversation's Attachments) say what each one is.
import type { UploadedFile } from "$lib/api/types";
import { formatDate, formatNumber, t } from "$lib/i18n.svelte";

/** Who it came from: the user, or the tool that brought it (an MCP tool as "server: tool"). */
export function source(f: UploadedFile): string {
  const [, server, tool] = f.tool.match(/^mcp__(.+?)__(.+)$/) ?? [];
  return server ? `${server}: ${tool}` : f.tool || t("files.you");
}

/** Which of `listed` (the conversation's files) is the one at `index` in a user message's `names`; null once it's gone.
 * `notes` are the message's files as the model got them, each with its name and where it's saved
 * (core/conversation/message_text.py), since several can have the same name. */
export function attachedFile(names: string[], index: number, notes: string[], listed: UploadedFile[]): UploadedFile | null {
  const name = names[index];
  const before = names.slice(0, index).filter((n) => n === name).length;
  const note = notes.filter((n) => n.startsWith(`[File ${name} (`))[before];
  return (note && listed.find((f) => note.endsWith(`/${f.path}]`))) || null;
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
