// The one panel at the right of each conversation (ui/chat/RightPanel.svelte): its coding agents' work, what
// else it has in the background, its files, those attached to it and its context, a tab each. It always shows, whole or collapsed to a strip (sidebar.svelte.ts). The tab each conversation's was left on is kept per browser (storage can be
// unavailable).
export const NARROW = "(max-width: 900px)";

const TABS = ["agents", "tasks", "files", "attachments", "context"] as const;
export type SideTab = (typeof TABS)[number];

const KEY = "lo9i.sideTabs";
// What was kept while the panel could be closed.
const OLD_KEY = "lo9i.sidePanels";
// How many conversations' tabs are kept: the oldest go first, so storage doesn't grow with every conversation.
const KEPT_CONVERSATIONS = 200;

class SidePanels {
  #tabs = $state<Record<string, SideTab>>(load());

  tab(threadId: string): SideTab {
    return this.#tabs[threadId] ?? "agents";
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
    return Object.fromEntries(Object.entries(kept).filter(([, tab]) => TABS.includes(tab)));
  } catch {
    return {};
  }
}

export const sidePanels = new SidePanels();
