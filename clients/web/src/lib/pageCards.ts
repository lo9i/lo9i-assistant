// What the web app does for a plugin page's cards (docs/page-cards.md): it loads and saves the layout the user gave them, which
// the page asks for in messages (lib/pages.ts, cardsAsked).
import type { PageCardsGroup } from "./api/client";
import type { CardLayout } from "./card";
import { LOAD_CARDS, RESET_CARDS, type CardsAsked } from "./pages";

type Told = { type: typeof LOAD_CARDS | typeof RESET_CARDS; key: string; cards: CardLayout[] | null };

export class PageCardsKeeper {
  // One request at a time, in the order asked, so the last layout saved is the last one asked for, and one loaded after
  // a save has it.
  private queue: Promise<unknown> = Promise.resolve();

  constructor(private readonly client: Pick<PageCardsGroup, "load" | "save" | "reset">) {}

  /** Does what `plugin`'s page asked, and says what to tell it back, null for nothing. */
  answer(plugin: string, asked: CardsAsked): Promise<Told | null> {
    const done = this.queue.then(() => this.ask(plugin, asked));
    this.queue = done.catch(() => {});
    return done;
  }

  private async ask(plugin: string, asked: CardsAsked): Promise<Told | null> {
    if ("load" in asked) return { type: LOAD_CARDS, key: asked.load, cards: await this.client.load(plugin, asked.load) };
    if ("save" in asked) {
      await this.client.save(plugin, asked.save, asked.cards);
      return null;
    }
    await this.client.reset(plugin, asked.reset);
    return { type: RESET_CARDS, key: asked.reset, cards: null };
  }
}
