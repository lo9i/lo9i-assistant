// lo9i's card, <lo9i-card> in a <lo9i-cards> grid (docs/page-cards.md): the script the daemon serves to plugins' pages,
// built into the app too, so a card is one thing everywhere. Importing this defines both elements.
import "../../../../src/lo9i/daemon/page_assets/card.js";

/** A card as the user laid it out, in a list in their order: its width in columns, 0 for the one it comes with, and
 * whether it's collapsed down to its title bar. What the grid's `layout` takes and its `layoutchange` event carries. */
export type CardLayout = { id: string; columns: number; collapsed: boolean };
