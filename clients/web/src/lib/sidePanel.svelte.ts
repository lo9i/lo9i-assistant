// The one panel at the right of each conversation (ui/chat/RightPanel.svelte): what it has in the background and, as
// its second tab, its files. Hidden until the conversation starts something in the background, which opens it once per
// new item: closed by the user, only something newer opens it again. Files open it too, when the user asks. What each
// conversation's was left at, and the items it opened for, are kept per browser (storage can be unavailable). On a
// narrow screen it covers the chat, so there it starts closed and only the user opens it.
import type { BackgroundItem } from "$lib/api/types";
import { ended, itemKey } from "$lib/chat/backgroundWork";

export const NARROW = "(max-width: 900px)";

export type SideTab = "tasks" | "files";
type Kept = { open: boolean; tab: SideTab; seen: string[] };

const KEY = "lo9i.sidePanels";
// How many conversations' choices are kept: the oldest go first, so storage doesn't grow with every conversation.
const KEPT_CONVERSATIONS = 200;
// How many items no longer listed are remembered, for one that leaves the list for a moment (a check about to run).
const KEPT_GONE = 50;
const CLOSED: Kept = { open: false, tab: "tasks", seen: [] };

export function isNarrow(): boolean {
  try {
    return window.matchMedia(NARROW).matches;
  } catch {
    return false;
  }
}

class SidePanels {
  #kept = $state<Record<string, Kept>>(load());
  // The conversations whose items were read since the page loaded.
  #read = new Set<string>();

  isOpen(threadId: string): boolean {
    return this.#of(threadId).open;
  }

  tab(threadId: string): SideTab {
    return this.#of(threadId).tab;
  }

  show(threadId: string, tab: SideTab): void {
    this.#set(threadId, { open: true, tab });
  }

  close(threadId: string): void {
    this.#set(threadId, { open: false });
  }

  /** The conversation's items as just read: one it hadn't opens the panel, left as it is when open already. Read for
   * the first time on this page, those that ended before don't: only what's still going on is news. */
  noticed(threadId: string, items: readonly BackgroundItem[]): void {
    const first = !this.#read.has(threadId);
    this.#read.add(threadId);
    const { open, seen } = this.#of(threadId);
    const known = new Set(seen);
    const fresh = items.filter((item) => !known.has(itemKey(item)));
    if (!fresh.length) return;
    const listed = new Set(items.map(itemKey));
    const gone = seen.filter((key) => !listed.has(key)).slice(-KEPT_GONE);
    const opens = !open && !isNarrow() && fresh.some((item) => launched(item) && !(first && ended(item)));
    this.#set(threadId, { seen: [...gone, ...listed], ...(opens ? { open: true, tab: "tasks" } : {}) });
  }

  #of(threadId: string): Kept {
    return this.#kept[threadId] ?? CLOSED;
  }

  #set(threadId: string, change: Partial<Kept>): void {
    const next = { ...this.#of(threadId), ...change };
    delete this.#kept[threadId];
    this.#kept[threadId] = next;
    const entries = Object.entries(this.#kept);
    if (entries.length > KEPT_CONVERSATIONS) this.#kept = Object.fromEntries(entries.slice(-KEPT_CONVERSATIONS));
    try {
      localStorage.setItem(KEY, JSON.stringify(this.#kept));
    } catch {
      // Kept for this page only.
    }
  }
}

/** A check is started when it's scheduled: its running, or having run, is no new work. */
function launched(item: BackgroundItem): boolean {
  return item.kind !== "follow_up" || item.status === "scheduled";
}

function load(): Record<string, Kept> {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    if (typeof kept !== "object" || kept === null) return {};
    const narrow = isNarrow();
    return Object.fromEntries(
      Object.entries(kept)
        .filter((entry): entry is [string, Kept] => isKept(entry[1]))
        .map(([id, k]) => [id, narrow ? { ...k, open: false } : k]),
    );
  } catch {
    return {};
  }
}

function isKept(value: unknown): value is Kept {
  if (typeof value !== "object" || value === null) return false;
  const { open, tab, seen } = value as Record<string, unknown>;
  return typeof open === "boolean" && (tab === "tasks" || tab === "files") && Array.isArray(seen);
}

export const sidePanels = new SidePanels();
