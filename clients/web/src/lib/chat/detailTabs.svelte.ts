// The background items and files open as tabs beside the chat in each conversation (ui/chat/DetailTabs.svelte), while the
// app is open: one shows at a time in the chat's place, and closing it goes back to the chat. A tab keeps its item as it was
// opened, so it stays while the item leaves the list for a moment (a check about to run).
import type { UploadedFile } from "$lib/api/types";
import type { Card } from "./backgroundWork";
import { fullPath } from "./folderTree.svelte";

/** A file of the folder panel. Its key is its full path, so it opens once whichever folder it's reached from. */
export type FileTab = {
  kind: "file";
  key: string;
  title: string;
  /** Its full path. */
  whole: string;
  /** The folder it was opened from, "~" for the home folder, and its path there. */
  folder: string;
  path: string;
};
/** A file attached in the conversation, by the user or a tool. Its key is where it's kept, so it opens once. */
export type AttachmentTab = { kind: "attachment"; key: string; title: string; whole: string; file: UploadedFile };
export type OpenFile = FileTab | AttachmentTab;
export type DetailTab = Card | OpenFile;

type Tabs = { open: DetailTab[]; shown: string | null };
const NONE: Tabs = { open: [], shown: null };

class DetailTabs {
  #tabs = $state<Record<string, Tabs>>({});

  of(threadId: string): Tabs {
    return this.#tabs[threadId] ?? NONE;
  }

  /** Shows the item's tab, opening it when it isn't. */
  open(threadId: string, card: DetailTab): void {
    const { open } = this.of(threadId);
    this.#tabs[threadId] = { open: open.some((c) => c.key === card.key) ? open : [...open, card], shown: card.key };
  }

  /** Shows an open tab, or the chat (null). */
  show(threadId: string, key: string | null): void {
    this.#tabs[threadId] = { ...this.of(threadId), shown: key };
  }

  close(threadId: string, key: string): void {
    const { open, shown } = this.of(threadId);
    this.#tabs[threadId] = { open: open.filter((c) => c.key !== key), shown: shown === key ? null : shown };
  }
}

export const detailTabs = new DetailTabs();

/** The tab of the file at `path` in `folder`, whose full path is `root`. */
export function fileTab(folder: string, root: string, path: string): FileTab {
  const whole = fullPath(root, path);
  return { kind: "file", key: `file:${whole}`, title: path.split("/").pop() ?? path, whole, folder, path };
}

export function attachmentTab(file: UploadedFile): AttachmentTab {
  return { kind: "attachment", key: `attachment:${file.path}`, title: file.name, whole: file.full_path, file };
}

export function isFile(tab: DetailTab): tab is OpenFile {
  return tab.kind === "file" || tab.kind === "attachment";
}

/** The path in the folder at `root` of the file whose tab is `key`; null for any other tab, or a file elsewhere. */
export function pathIn(root: string, key: string | null): string | null {
  const start = `file:${fullPath(root, "x").slice(0, -1)}`;
  return root && key?.startsWith(start) ? key.slice(start.length) : null;
}
