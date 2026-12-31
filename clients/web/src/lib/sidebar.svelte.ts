// Whether what sits at each side of the app shows whole or as a thin strip: the sidebar at the left (labels or only
// icons), the side panel at the right of a conversation (ui/chat/RightPanel.svelte), and the Ask card at the right of a
// plugin's page or a Settings one (ui/pages/AskPanel.svelte), closed until opened. Each is kept per browser; storage can be unavailable.
class Collapsible {
  #key: string;
  collapsed = $state(false);
  /** Collapsed but shown whole for a moment, while the pointer is over it (never kept). */
  peek = $state(false);

  constructor(key: string, collapsed = false) {
    this.#key = key;
    this.collapsed = read(key) ?? collapsed;
  }

  toggle(): void {
    this.collapsed = !this.collapsed;
    this.peek = false;
    try {
      localStorage.setItem(this.#key, this.collapsed ? "collapsed" : "open");
    } catch {
      // Kept for this page only.
    }
  }
}

/** As it was left, null when it never was. */
function read(key: string): boolean | null {
  try {
    const kept = localStorage.getItem(key);
    return kept === null ? null : kept === "collapsed";
  } catch {
    return null;
  }
}

const itemsLists = new Map<string, Collapsible>();

/** The list of what a plugin's page holds, under it in the sidebar (ui/PageItems.svelte): folded or not. */
export function itemsList(plugin: string): Collapsible {
  let list = itemsLists.get(plugin);
  if (!list) itemsLists.set(plugin, (list = new Collapsible(`lo9i.sidebar.items.${plugin}`)));
  return list;
}

export const sidebar = new Collapsible("lo9i.sidebar");
export const sidePanel = new Collapsible("lo9i.sidePanel");
export const askPanel = new Collapsible("lo9i.askPanel", true);
