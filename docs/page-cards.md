# Page cards

A plugin's web page can lay its cards out as lo9i's Home does: the user moves a card by dragging its header, sets its
width by dragging its right edge, which snaps to the page's columns, and collapses it down to its header. lo9i keeps the layout, so it's the same in every
browser and after a reload.

## Using it

Put the cards in one element, mark each with `data-card` and give it a `header` with its title. Then include lo9i's
script, served to every page at `/_lo9i/cards.js`:

```html
<div id="parts" data-cards="trip">
  <section class="card" data-card="map" data-columns="full"><header><h2>Map</h2></header>…</section>
  <section class="card" data-card="itinerary" data-columns="half"><header><h2>Itinerary</h2></header>…</section>
</div>
<script src="/_lo9i/cards.js"></script>
```

- `data-cards`: the layout's key, on the element whose children are the cards, which needs an `id`. Nothing else has to
  be called, also when the page draws the element again or brings another (htmx). A page that makes its grid later in its own
  script calls `lo9i.cards({ grid, key })` instead, `grid` being the element or a selector.
- The key: which of the page's layouts it is. A page that shows many things of one kind (a trip each) uses one key, so
  they all share the layout. Several grids on one page may share a key too (a month's cards each): a card with the same
  `data-card` in more than one is placed, sized and collapsed alike, and the way back is under the last.
- `data-card`: the card's id. Keep it: the layout is saved by it. Ids and keys are up to 64 letters, digits, `-` and `_`.
- `data-columns`: the width the card has until the user changes it: a number of columns, `full` for the whole width or
  `half` for half the columns there are. Without it, one column.

The order in the page is the layout it comes with. A card the user never placed goes after the one before it in the page,
and one that isn't there now (an empty list) keeps its place for when it comes back.

The script sets the grid's columns and the cards' places, so leave `display`, `grid-*` and `gap` of that element, and the
cards' margins, to it. It uses the
app's color names (`--color-border`, `--color-text-muted`, `--color-accent`) when the page has them, and the page's
`lang`. The script's address is absolute and without a `?v=`: lo9i serves it `no-cache`.

## What the user gets

As on Home (`clients/web/src/lib/ui/home/SectionCard.svelte`):

- Columns of at least 320px, up to four a card, each card right under the one above it.
- Dragging the header moves the card, and a bar shows where it goes. The arrows in the header, shown on hover and always
  on a touch screen, move it one place.
- Dragging the right edge resizes it: a short pull gives it one column more or less, then one per column. ← and → do too
  with the edge focused. Its tooltip and cursor say which ways it can go; on one column there's nothing to resize. A page
  that draws its cards again meanwhile doesn't end the drag.
- The chevron beside the title collapses the card down to its header, and expands it again. The cards under it move up, and
  a collapsed one is still moved and resized. The script puts the chevron in the header's heading, after its grip, and hides
  every child of the card but its `header` (`display: none`), so a page has nothing to do; one that draws by its size (a
  chart, a map) draws again when it's shown, with a `ResizeObserver`. A card without a `header` can't be collapsed.
- **Use the original layout**, under the cards once the user changed something, goes back to the page's own, every card expanded. The app asks
  first, in its own dialog.

## How it works

The page can't call the daemon, so the script asks the web app around it with messages (`cardsAsked` in
`clients/web/src/lib/pages.ts`, `lib/pageCards.ts`), which the app takes only from the page's frame:

- `lo9i:cards:load` `{key}`, answered with the same type and `{key, cards}`: `[{id, columns, collapsed}]` in
  order, `columns` 0 for the page's own width, or null without a layout. The cards wait for it unseen, up to 800 ms.
- `lo9i:cards:save` `{key, cards}` after each change.
- `lo9i:cards:reset` `{key}`, answered with the same once the user said yes.

The app fills in the plugin, so a page reaches only its own layouts, and calls `GET`, `PUT` and `DELETE`
`/pages/<plugin>/cards/<key>` (`daemon/page_cards.py`), a Store record per plugin and key (`core/mcp/page_cards.py`).

The script's sums are Home's (`clients/web/src/lib/home.ts`), copied, since a page can't load the app's code.
`clients/web/src/lib/pageCards.test.ts` fails when they stop agreeing: change both.
