# Cards

lo9i's cards are one feature, the same on every page of the app (Home, Chat's list, Jobs, each tab of Settings…) and in every
plugin's page: cards in their grid,
which the user moves, sets the width of and collapses, their layout kept by lo9i, so it's the same in every browser and after
a reload, with a way back to the original one. A card always comes with its grid, and a page with cards has all of it:
there's no card on its own, and nothing turns a part of it off. A box a page draws itself (`.surface--glass`, `.card`, `.tile`) is a
card outside this feature: don't. What's in a card is rows, tables and fields, not more boxes.

It's two custom elements, `<lo9i-card>` and `<lo9i-cards>`, in plain JavaScript (`src/lo9i/daemon/page_assets/card.js`): a
page loads it from `/_lo9i/card.js`, and the web app builds the same file in (`clients/web/src/lib/card.ts`). What a card
draws is in its shadow root, out of reach of the page's styles and of what draws the page again (htmx); its content, title
and actions stay the page's own elements.

## Using it

```html
<lo9i-cards key="trip">
  <lo9i-card name="map" columns="full" heading="Map">
    <button slot="actions">Edit</button>
    …its content…
  </lo9i-card>
  <lo9i-card name="itinerary" columns="half" heading="Itinerary">…</lo9i-card>
</lo9i-cards>
<script src="/_lo9i/card.js" defer></script>
```

Nothing has to be called, also when the page draws a card or the whole grid again. The page needs `/_lo9i/page.css`
([page-assets.md](page-assets.md)), whose colors the cards take.

`<lo9i-cards>`, the grid; the cards are its children:

- `key`: the layout's name. A page that shows many things of one kind (a trip each) uses one key, so they all share the
  layout. Several grids on one page may share a key too (a month's cards each): a card with the same `name` in more than
  one is placed, sized and collapsed alike, and the way back is under the last. A grid without one, or without its
  `layout` (below), is a mistake, said in the browser's console.
- It's `waiting` (an attribute) until its layout has come, unseen; the page can watch for it to go before scrolling to a card.

`<lo9i-card>`:

- `name`: the card's id. Keep it: the layout is saved by it. Names and keys are up to 64 letters, digits, `-` and `_`.
- `heading`: its title. For more than words (a tag, a count), put an element in `slot="title"` and keep `heading` for what
  its buttons are called by.
- `columns`: the width it has until the user changes it: a number of columns, `full` for the whole width, `half` for half
  the columns there are, or `rest` for all but one, for a table beside its one-column details (the whole width where there
  are only two). Without it, one column.
- `flush`: its content goes from edge to edge, with no space around or between (a list of rows, a map).
- `full-screen`: it has a button that shows it over the whole page, until pressed again or Esc. In a plugin's page that's the
  page's frame, and no element around the card may be a container (`container-type`) or have a filter, which would hold it.

Its slots, each for one element or several, all children of the card:

- `icon`, before the title. `title`. `sub`, under the title, also while it's collapsed.
- `actions`, at the right of the title bar, before the card's own arrows and full-screen button: buttons, an amount. One with
  `data-on-hover` shows, and takes room, only while the pointer or the focus is on the card. A count (`.pill`, `.count`) comes
  before the others. The title bar is always one line. A long title is cut short, whole in its tooltip, but keeps
  `--card-title-room` (100px) of its words, and what doesn't fit beside it makes room, in this order:
  - a search box (`<input type="search">`, `.search`, or anything with `data-search` around one) narrows, then becomes a
    button that opens it over the title while it has the focus, marked while something is searched;
  - buttons, lists and other controls go in a ⋯ menu, the first ones first, so put the main one last. One as small as an icon
    stays;
  - words (anything without a control in it) are cut short, whole in their tooltip.

  Give each action the slot itself: those in one element make room together. While the menu is open what's in it has the slot
  `more`, so don't look for actions by their slot.
- Anything without a slot is its content.

The page's own touches go on the element (`lo9i-card { … }`), and on `::part(header)`, `::part(title)` and `::part(body)`. The
card is `[collapsed]` or `[maximized]` when it is. The grid sets the cards' places: leave their `order`, `grid-*` and
margins to it.

The order in the page is the layout it comes with. A card the user never placed goes after the one before it in the page,
and one that isn't there now (an empty list) keeps its place for when it comes back.

A `<lo9i-card>` goes right in a `<lo9i-cards>`, with no element between them: anywhere else it can't be moved, resized or
collapsed, and the browser's console says it's a mistake. One card alone in a page has a grid too.

With `scrolls`, the card is never taller than the window and its content scrolls under the title bar (on a narrow screen, the
page does); for a list that loads more as it's scrolled, a `scroll` event is sent on the card itself. `class="lined"` puts a line
under the title bar, for a `flush` one.

A list and the details of what's picked in it are two cards of one grid:

```html
<lo9i-cards key="customers">
  <lo9i-card name="customers" heading="Customers" columns="rest" flush scrolls class="lined">
    <span slot="actions" class="pill">12</span>
    <table class="data-table">…</table>
  </lo9i-card>
  <lo9i-card name="customer" heading="Ada" class="details">
    <dl>…</dl>
    <div class="actions">…</div>
  </lo9i-card>
</lo9i-cards>
```

What's in a card is laid out by the card's width, which the user sets: `@container card (max-width: …)`, not `@media`.
`.hide-narrow` and `.hide-sm` hide in one of up to 560px too.

## What the user gets

- Columns of at least 320px, up to four a card, each card right under the one above it.
- Dragging the title bar moves the card to where it's dropped, and a bar as wide as the card shows where: over the card under
  the pointer from its upper half, under it from its lower one, and at the end of a column from the empty space below it. A
  button or a field in the title bar doesn't drag. The arrows there, shown on hover and always on a touch screen, move it one
  place in its column, and past its ends to the end of the column before or the top of the one after.
- Moving one leaves every other card in its column: they only make room, or close up where it was. Each keeps that column
  while the page has as many; with more or fewer (another window, a phone), the cards are placed again in their order, down the
  page and across.
- Dragging either side edge resizes it: a short pull gives it one column more or less, then one per column. ← and → move the
  edge that has the focus. The left one takes the columns before the card, or leaves them: the right one stays where it is,
  and so does every other card's column, as when one is moved, so only what's in the way goes down, or up into the room left.
  An edge's tooltip and cursor say which ways it can go, and one with none isn't there: the left one of a card one column wide
  in the first column, and both on one column. A page that draws its cards again meanwhile doesn't end the drag.
- The chevron collapses the card down to its title bar, and expands it again. A collapsed one is still moved and resized. One
  that draws by its size (a chart, a map) draws again when it's shown, with a `ResizeObserver`.
- Collapsing or expanding one leaves its title bar where it is on the screen, and every card in its column and order: only
  what's under it moves. Until the user moves one, a card's column is picked by the heights the cards have
  expanded, and kept from the first thing pressed in a card until one is resized, added or gone, or the page's columns change.
- **Use the original layout**, under the cards once the user changed something, goes back to the page's own, every card
  expanded. The app asks first, in its own dialog.

Its words follow the page's `lang`, in English and Spanish.

## How it works

A plugin's page can't call the daemon, so the grid asks the web app around it with messages (`cardsAsked` in
`clients/web/src/lib/pages.ts`, `lib/pageCards.ts`), which the app takes only from the page's frame:

- `lo9i:cards:load` `{key}`, answered with the same type and `{key, cards}`: `[{id, columns, collapsed, column,
  of_columns}]` in order, or null without a layout: `columns` 0 for the page's own width, `column` the one (from 1) it was left
  in on a page of `of_columns`, 0 while none was moved or
  resized by its left edge. The cards wait for it unseen, up to 800 ms.
- `lo9i:cards:save` `{key, cards}` after each change.
- `lo9i:cards:reset` `{key}`, answered with the same once the user said yes.

The app fills in the plugin, so a page reaches only its own layouts, and calls `GET`, `PUT` and `DELETE`
`/pages/<plugin>/cards/<key>` (`daemon/page_cards.py`), a Store record per plugin and key (`core/mcp/page_cards.py`).

The app's own pages give the grid its layout instead of a key: its `layout` property takes the cards (the same list), null for
the page's own, or undefined until it's known, while they wait unseen. Each change comes as a `layoutchange` event with all
the cards in its `detail`, and **Use the original layout** as a `layoutreset` event, for the page to ask and give null.

- Home (`clients/web/src/routes/home/+page.svelte`) keeps it in its sections (`laidOut` and `layoutOf` in `lib/home.ts`); going
  back (`DELETE /home/layout`) keeps the sections, the built-in ones first.
- Every other page, and each tab of Settings: its cards (`Card.svelte`) are in a `CardGrid.svelte` with an id of its own, a Store
  record each (`core/settings_cards.py`; `GET /settings/cards`, `PUT` and `DELETE /settings/cards/<id>`). In Chat's list as cards
  each conversation is one, forgotten with the conversation.

`clients/web/src/lib/card.test.ts` tests both elements. Installed pages use these attributes, slots and parts, so none is
renamed or removed.
