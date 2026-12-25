// Whether what sits at each side of the app shows whole or as a thin strip: the sidebar at the left (labels or only
// icons) and the side panel at the right of a conversation (ui/chat/RightPanel.svelte). Each is kept per browser;
// storage can be unavailable.
class Collapsible {
  #key: string;
  collapsed = $state(false);

  constructor(key: string) {
    this.#key = key;
    this.collapsed = read(key);
  }

  toggle(): void {
    this.collapsed = !this.collapsed;
    try {
      localStorage.setItem(this.#key, this.collapsed ? "collapsed" : "open");
    } catch {
      // Kept for this page only.
    }
  }
}

function read(key: string): boolean {
  try {
    return localStorage.getItem(key) === "collapsed";
  } catch {
    return false;
  }
}

export const sidebar = new Collapsible("lo9i.sidebar");
export const sidePanel = new Collapsible("lo9i.sidePanel");
