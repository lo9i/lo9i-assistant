// lo9i's card, <lo9i-card> in a <lo9i-cards> grid (docs/page-cards.md): the script the daemon serves to plugins' pages,
// built into the app too, so a card is one thing everywhere. Importing this defines both elements.
import "../../../../src/lo9i/daemon/page_assets/card.js";

/** A card as the user laid it out, in a list in their order: its width in columns, 0 for the one it comes with,
 * whether it's collapsed down to its title bar, and the column (from 1) it was left in on a page of `of_columns`, none
 * or 0 while the user moved nothing. What the grid's `layout` takes and its `layoutchange` event carries. */
export type CardLayout = { id: string; columns: number; collapsed: boolean; column?: number; of_columns?: number };
