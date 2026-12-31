// What a plugin's page holds, listed under it in the sidebar (docs/page-items.md).
import type { PageItem } from "./api/types";

/** Shown at most in the sidebar: the last used. The page has the rest. */
export const SHOWN_ITEMS = 8;

/** The items the sidebar shows, and how many more there are. */
export function shownItems(items: PageItem[]): { shown: PageItem[]; more: number } {
  return { shown: items.slice(0, SHOWN_ITEMS), more: Math.max(0, items.length - SHOWN_ITEMS) };
}

/** Which item the plugin's page open here shows, as the page says (`lo9i:item`), for the sidebar to mark it. */
class ItemShown {
  private current = $state.raw<{ plugin: string; id: string | null } | null>(null);

  set(plugin: string, id: string | null): void {
    this.current = { plugin, id };
  }

  is(plugin: string, id: string): boolean {
    return this.current?.plugin === plugin && this.current.id === id;
  }
}

export const itemShown = new ItemShown();
