// Which of Settings' cards are collapsed to their title bar: one list for the whole app, kept by the daemon, so a card
// stays as it was left after a reload and in every browser. Read as the app opens, so Settings shows its cards as they are.
import { getContext, setContext } from "svelte";
import type { SettingsCardsGroup } from "./api/client";
import { resource, useDaemon, type Resource } from "./daemon.svelte";
import type { NoticeBoard } from "./notices";

export class SettingsCards {
  // What the user just changed, shown until the daemon's list has it.
  private changed = $state<Record<string, boolean>>({});

  constructor(
    private readonly client: Pick<SettingsCardsGroup, "collapse">,
    private readonly list: Pick<Resource<string[]>, "data" | "error">,
    private readonly notices: Pick<NoticeBoard, "report">,
  ) {}

  /** Not known yet: a card waits, unseen, instead of closing after it showed. */
  get waiting(): boolean {
    return this.list.data === undefined && this.list.error === null;
  }

  collapsed(card: string): boolean {
    return this.changed[card] ?? this.list.data?.includes(card) ?? false;
  }

  /** Shown at once, and taken back if it can't be saved. */
  async collapse(card: string, collapsed: boolean): Promise<void> {
    this.changed[card] = collapsed;
    try {
      await this.client.collapse(card, collapsed);
      this.list.data = [...(this.list.data ?? []).filter((id) => id !== card), ...(collapsed ? [card] : [])];
    } catch (e) {
      this.notices.report(e);
    }
    // A later change of the same card is still being saved: it stands.
    if (this.changed[card] === collapsed) delete this.changed[card];
  }
}

const KEY = Symbol("settingsCards");

/** Call in the app shell's setup; Settings' cards take it with useSettingsCards. */
export function provideSettingsCards(): void {
  const { client, notices } = useDaemon();
  const list = resource((c) => c.settingsCards.collapsed(), ["settings_cards"]);
  setContext(KEY, new SettingsCards(client.settingsCards, list, notices));
}

export function useSettingsCards(): SettingsCards {
  const cards = getContext<SettingsCards | undefined>(KEY);
  if (cards === undefined) throw new Error("useSettingsCards outside the app layout");
  return cards;
}
