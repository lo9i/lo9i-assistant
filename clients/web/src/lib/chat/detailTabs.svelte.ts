// The background items open as tabs beside the chat in each conversation (ui/chat/DetailTabs.svelte), while the app is
// open: one shows at a time in the chat's place, and closing it goes back to the chat. A tab keeps its item as it was
// opened, so it stays while the item leaves the list for a moment (a check about to run).
import type { Card } from "./backgroundWork";

type Tabs = { open: Card[]; shown: string | null };
const NONE: Tabs = { open: [], shown: null };

class DetailTabs {
  #tabs = $state<Record<string, Tabs>>({});

  of(threadId: string): Tabs {
    return this.#tabs[threadId] ?? NONE;
  }

  /** Shows the item's tab, opening it when it isn't. */
  open(threadId: string, card: Card): void {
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
