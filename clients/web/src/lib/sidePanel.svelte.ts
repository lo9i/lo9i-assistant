// The one panel at the right of each conversation (ui/chat/RightPanel.svelte): what it has in the background and, as
// its second tab, its files. It shows for as long as the conversation has something in the background, whole or
// collapsed to a strip (sidebar.svelte.ts). The tab each conversation's was left on is kept per browser (storage can be
// unavailable).
export const NARROW = "(max-width: 900px)";

export type SideTab = "tasks" | "files";

const KEY = "lo9i.sideTabs";
// What was kept while the panel could be closed.
const OLD_KEY = "lo9i.sidePanels";
// How many conversations' tabs are kept: the oldest go first, so storage doesn't grow with every conversation.
const KEPT_CONVERSATIONS = 200;

class SidePanels {
  #tabs = $state<Record<string, SideTab>>(load());

  tab(threadId: string): SideTab {
    return this.#tabs[threadId] ?? "tasks";
  }

  show(threadId: string, tab: SideTab): void {
    delete this.#tabs[threadId];
    this.#tabs[threadId] = tab;
    const entries = Object.entries(this.#tabs);
    if (entries.length > KEPT_CONVERSATIONS) this.#tabs = Object.fromEntries(entries.slice(-KEPT_CONVERSATIONS));
    try {
      localStorage.setItem(KEY, JSON.stringify(this.#tabs));
    } catch {
      // Kept for this page only.
    }
  }
}

function load(): Record<string, SideTab> {
  try {
    localStorage.removeItem(OLD_KEY);
    const kept: unknown = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    if (typeof kept !== "object" || kept === null) return {};
    return Object.fromEntries(Object.entries(kept).filter(([, tab]) => tab === "tasks" || tab === "files"));
  } catch {
    return {};
  }
}

export const sidePanels = new SidePanels();
