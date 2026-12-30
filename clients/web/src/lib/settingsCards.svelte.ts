// How the user laid out the cards of the app's pages, each of Settings' tabs included (a `tab` here is any of them): one
// list for the whole app, kept by the daemon, so a page shows the same after a reload and in every browser. Read as the app
// opens, so a page shows its cards where they are at once. Home's go with its sections.
import { getContext, setContext } from "svelte";
import type { SettingsCardsGroup } from "./api/client";
import type { CardLayout } from "./card";
import { resource, useDaemon, type Resource } from "./daemon.svelte";
import type { NoticeBoard } from "./notices";

type Layouts = Record<string, CardLayout[]>;

export class SettingsCards {
  // What the user just changed in a tab, null for its own layout, shown until the daemon's list has it.
  private changed = $state.raw<Record<string, CardLayout[] | null>>({});
  // One at a time, in the order asked, so the last layout saved is the last one the user made.
  private queue: Promise<unknown> = Promise.resolve();

  constructor(
    private readonly client: Pick<SettingsCardsGroup, "save" | "reset">,
    private readonly list: Pick<Resource<Layouts>, "data" | "error">,
    private readonly notices: Pick<NoticeBoard, "report">,
  ) {}

  /** The tab's cards as the user laid them out, null for its own layout, undefined until that's known: they wait, unseen,
   * instead of moving after they showed. */
  layout(tab: string): CardLayout[] | null | undefined {
    if (tab in this.changed) return this.changed[tab];
    if (this.list.data === undefined && this.list.error === null) return undefined;
    return this.list.data?.[tab] ?? null;
  }

  /** `cards` are all of the tab's, in order; null goes back to its own layout. Shown at once, and taken back if it can't
   * be saved. */
  keep(tab: string, cards: CardLayout[] | null): Promise<void> {
    this.changed = { ...this.changed, [tab]: cards };
    const kept = this.queue.then(() => this.save(tab, cards));
    this.queue = kept;
    return kept;
  }

  private async save(tab: string, cards: CardLayout[] | null): Promise<void> {
    // Changed again before its turn: only the last is saved, so it's kept at once.
    if (this.changed[tab] !== cards) return;
    try {
      await (cards ? this.client.save(tab, cards) : this.client.reset(tab));
      const { [tab]: _, ...others } = this.list.data ?? {};
      this.list.data = cards ? { ...others, [tab]: cards } : others;
    } catch (e) {
      this.notices.report(e);
    }
    // A later change of the same tab is still to be saved: it stands.
    if (this.changed[tab] !== cards) return;
    const { [tab]: _, ...pending } = this.changed;
    this.changed = pending;
  }
}

const KEY = Symbol("settingsCards");

/** Call in the app shell's setup; CardGrid takes it with useSettingsCards. */
export function provideSettingsCards(): void {
  const { client, notices } = useDaemon();
  const list = resource((c) => c.settingsCards.layouts(), ["settings_cards"]);
  setContext(KEY, new SettingsCards(client.settingsCards, list, notices));
}

export function useSettingsCards(): SettingsCards {
  const cards = getContext<SettingsCards | undefined>(KEY);
  if (cards === undefined) throw new Error("useSettingsCards outside the app layout");
  return cards;
}
