// Moving through a folder tree (the folder panel's, the folder picker's) from the keyboard, as Finder does: the arrow keys move the cursor (Right and
// Enter open a folder, Left closes one or goes to its parent, Enter on a file opens it), and typing a name's first
// letters jumps to the first entry shown that starts with them; the same letter typed again goes to the next one.
import type { FolderEntry } from "$lib/api/types";
import type { Listing } from "./folderTree.svelte";

/** What typing builds up is forgotten after this long without a key. */
export const TYPED_RESET_MS = 1000;

/** What a key does: the cursor moved to an entry, a folder opened or closed, a file opened. */
export type TreeMove =
  { kind: "cursor"; path: string } | { kind: "open"; path: string } | { kind: "close"; path: string } | { kind: "file"; path: string };

/** The entries shown, top to bottom: each folder's, and inside an open one its own right after it; only those `shows`
 * keeps when given (a folder picker's folders). */
export function shownEntries(
  listings: Record<string, Listing>,
  opened: Record<string, boolean>,
  shows?: (entry: FolderEntry) => boolean,
  path = "",
): FolderEntry[] {
  const listing = listings[path];
  if (!listing || !("contents" in listing)) return [];
  return listing.contents.entries
    .filter((entry) => !shows || shows(entry))
    .flatMap((entry) => (entry.folder && opened[entry.path] ? [entry, ...shownEntries(listings, opened, shows, entry.path)] : [entry]));
}

/** What an arrow key, Home, End or Enter does on `entries` with the cursor at `cursor`; null for any other key. */
export function arrowMove(key: string, entries: FolderEntry[], cursor: string | null, opened: Record<string, boolean>): TreeMove | null {
  if (!entries.length) return null;
  const at = entries.findIndex((e) => e.path === cursor);
  const entry = at < 0 ? null : entries[at];
  const to = (index: number): TreeMove => ({ kind: "cursor", path: entries[Math.max(0, Math.min(entries.length - 1, index))].path });
  switch (key) {
    case "ArrowDown":
      return to(at + 1);
    case "ArrowUp":
      return to(at < 0 ? 0 : at - 1);
    case "Home":
      return to(0);
    case "End":
      return to(entries.length - 1);
    case "ArrowRight":
      return entry ? intoFolder(entry, entries[at + 1], opened) : to(0);
    case "Enter":
      if (!entry) return null;
      return entry.folder ? (opened[entry.path] ? null : { kind: "open", path: entry.path }) : { kind: "file", path: entry.path };
    case "ArrowLeft":
      return entry ? outOf(entry, opened) : to(0);
  }
  return null;
}

/** Right on a folder opens it, and on an open one moves into it; on a file it does nothing. */
function intoFolder(entry: FolderEntry, next: FolderEntry | undefined, opened: Record<string, boolean>): TreeMove | null {
  if (!entry.folder) return null;
  if (!opened[entry.path]) return { kind: "open", path: entry.path };
  return next && next.path.startsWith(`${entry.path}/`) ? { kind: "cursor", path: next.path } : null;
}

/** Left on an open folder closes it; on anything else it goes to its parent, at the top it stays. */
function outOf(entry: FolderEntry, opened: Record<string, boolean>): TreeMove | null {
  if (entry.folder && opened[entry.path]) return { kind: "close", path: entry.path };
  const slash = entry.path.lastIndexOf("/");
  return slash < 0 ? null : { kind: "cursor", path: entry.path.slice(0, slash) };
}

/** The letters typed so far, building up while they come within TYPED_RESET_MS of each other. */
export class TypeAhead {
  private typed = "";
  private last = -Infinity;

  constructor(private readonly now: () => number = () => Date.now()) {}

  /** The entry `key` (one character) moves the cursor to, from `cursor`; null when no name matches. */
  next(key: string, entries: FolderEntry[], cursor: string | null): string | null {
    const time = this.now();
    if (time - this.last > TYPED_RESET_MS) this.typed = "";
    this.last = time;
    this.typed += key.toLowerCase();
    const names = entries.map((e) => e.name.toLowerCase());
    if (this.typed.length > 1 && [...this.typed].every((c) => c === this.typed[0])) {
      return cycled(names, entries, this.typed[0], cursor);
    }
    const found = names.findIndex((name) => name.startsWith(this.typed));
    return found < 0 ? null : entries[found].path;
  }
}

/** The next entry after the cursor starting with `letter`, from the top again after the last. */
function cycled(names: string[], entries: FolderEntry[], letter: string, cursor: string | null): string | null {
  const at = entries.findIndex((e) => e.path === cursor);
  for (let step = 1; step <= names.length; step++) {
    const index = (at + step + names.length) % names.length;
    if (names[index].startsWith(letter)) return entries[index].path;
  }
  return null;
}

/** Whether `event` is a letter, digit or sign typed to find a name, not a shortcut or a key that moves. */
export function typedKey(event: KeyboardEvent): boolean {
  return event.key.length === 1 && event.key !== " " && !event.ctrlKey && !event.metaKey && !event.altKey;
}

/** The clipboard shortcuts on the entry the keyboard is on, with Cmd as in Finder: C copies the file or folder itself
 * (to paste in Finder), Shift+C its full path as text, V pastes the files on the clipboard into it (or its folder). */
export function clipboardShortcut(event: KeyboardEvent): "copy" | "copyPath" | "paste" | null {
  if (!event.metaKey || event.ctrlKey || event.altKey) return null;
  if (event.code === "KeyC") return event.shiftKey ? "copyPath" : "copy";
  return event.code === "KeyV" && !event.shiftKey ? "paste" : null;
}
