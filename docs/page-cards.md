# Cards

lo9i's card is one component, the same on Home and in every plugin's page: a title bar over its content, with a chevron
that collapses it. In a grid the user moves the cards, sets their width and collapses them, and lo9i keeps the layout, so it's
the same in every browser and after a reload. Don't build a card, a grid or a collapsing part in a plugin.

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
  one is placed, sized and collapsed alike, and the way back is under the last. Without a key nothing is kept.
- `fixed`: the cards only collapse, each keeping its own `collapsed` as one outside a grid does, and the page has its own way
  to order them. They're one column wide and read down one column, then the next, as the app's About you.
- It's `waiting` (an attribute) until its layout has come, unseen; the page can watch for it to go before scrolling to a card.

`<lo9i-card>`:

- `name`: the card's id. Keep it: the layout is saved by it. Names and keys are up to 64 letters, digits, `-` and `_`.
- `heading`: its title. For more than words (a tag, a count), put an element in `slot="title"` and keep `heading` for what
  its buttons are called by.
- `columns`: the width it has until the user changes it: a number of columns, `full` for the whole width or `half` for
  half the columns there are. Without it, one column.
- `flush`: its content goes from edge to edge, with no space around or between (a list of rows, a map).
- `full-screen`: it has a button that shows it over the whole page, until pressed again or Esc. In a plugin's page that's the
  page's frame, and no element around the card may be a container (`container-type`) or have a filter, which would hold it.

Its slots, each for one element or several, all children of the card:

- `icon`, before the title. `title`. `sub`, under the title, also while it's collapsed.
- `actions`, at the right of the title bar: buttons, an amount. One with `data-on-hover` shows only while the pointer or the
  focus is on the card. Where they'd leave the title less than `--card-title-room` (132px), they go under it.
- Anything without a slot is its content.

The page's own touches go on the element (`lo9i-card { … }`), and on `::part(header)`, `::part(title)` and `::part(body)`. The
card is `[collapsed]` or `[maximized]` when it is. The grid sets the cards' places: leave their `order`, `grid-*` and
margins to it.

The order in the page is the layout it comes with. A card the user never placed goes after the one before it in the page,
and one that isn't there now (an empty list) keeps its place for when it comes back.

A `<lo9i-card>` outside a grid only collapses. With a `key` of its own that's kept as a layout; without one it lasts while the
page is open, or is kept by whoever sets its `collapsed` attribute and hears its `collapsechange` event (`detail`: whether
it's collapsed now), as the app does for Settings' cards (`clients/web/src/lib/ui/Card.svelte`). There, with `scrolls`, its
content scrolls under the title bar when the page limits the card's height.

## What the user gets

- Columns of at least 320px, up to four a card, each card right under the one above it.
- Dragging the title bar moves the card, and a bar shows where it goes; a button or a field in it doesn't drag. The arrows
  there, shown on hover and always on a touch screen, move it one place.
- Dragging the right edge resizes it: a short pull gives it one column more or less, then one per column. ← and → do too
  with the edge focused. Its tooltip and cursor say which ways it can go; on one column there's nothing to resize. A page
  that draws its cards again meanwhile doesn't end the drag.
- The chevron collapses the card down to its title bar, and expands it again. A collapsed one is still moved and resized. One
  that draws by its size (a chart, a map) draws again when it's shown, with a `ResizeObserver`.
- Collapsing or expanding one leaves its title bar where it is on the screen, and every card in its column and order: only
  what's under it moves. A card's column is picked by the heights the cards have expanded, and kept from the first one
  collapsed until a card is moved, resized, added or gone, or the page's columns change.
- **Use the original layout**, under the cards once the user changed something, goes back to the page's own, every card
  expanded. The app asks first, in its own dialog.

Its words follow the page's `lang`, in English and Spanish.

## How it works

A plugin's page can't call the daemon, so the grid asks the web app around it with messages (`cardsAsked` in
`clients/web/src/lib/pages.ts`, `lib/pageCards.ts`), which the app takes only from the page's frame:

- `lo9i:cards:load` `{key}`, answered with the same type and `{key, cards}`: `[{id, columns, collapsed}]` in
  order, `columns` 0 for the page's own width, or null without a layout. The cards wait for it unseen, up to 800 ms.
- `lo9i:cards:save` `{key, cards}` after each change.
- `lo9i:cards:reset` `{key}`, answered with the same once the user said yes.

The app fills in the plugin, so a page reaches only its own layouts, and calls `GET`, `PUT` and `DELETE`
`/pages/<plugin>/cards/<key>` (`daemon/page_cards.py`), a Store record per plugin and key (`core/mcp/page_cards.py`).

Whoever keeps a layout itself gives it instead of a key: the grid's `layout` property takes the cards (the same list), and each
change comes as a `layoutchange` event with all of them in its `detail`. Home does (`clients/web/src/routes/home/+page.svelte`),
since its layout is its sections' own (`laidOut` and `layoutOf` in `lib/home.ts`), with its own way back.

`clients/web/src/lib/card.test.ts` tests both elements. Installed pages use these attributes, slots and parts, so none is
renamed or removed.
