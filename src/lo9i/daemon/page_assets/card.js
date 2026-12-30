// @ts-nocheck: a plain script, served as it is to plugins' pages (/_lo9i/card.js) and bundled into the web app.
//
// lo9i's cards, the same on Home, in Settings and in plugins' pages (docs/page-cards.md): one feature in two elements,
// always together. <lo9i-card> is a title bar over its content: a chevron that collapses it, an icon, its title, and its
// actions at the right. <lo9i-cards> is the grid it has to be in, where the user moves the cards by their title bar and sets
// their width by either side edge, which snaps to its columns, their layout kept, with a way back to the page's own:
//
//   <lo9i-cards key="trip">
//     <lo9i-card name="map" columns="full" heading="Map"><button slot="actions">Edit</button> …its content… </lo9i-card>…
//   </lo9i-cards>
//   <script src="/_lo9i/card.js" defer></script>
//
// What they draw is in their shadow roots, so a page's styles and what draws the page again (htmx) never touch it; the
// content and the actions stay the page's. In a plugin's page the layout is loaded and saved by the web app around it,
// asked with messages, as a page's scripts can't call the daemon (daemon/pages.py); the app's own pages give it and save it.
(() => {
  // Not in a browser (the web app's components rendered in a test), or defined already.
  if (!globalThis.customElements || customElements.get("lo9i-card")) return;
  // The pages are served on the web app's port plus this (daemon/origins.py).
  const PAGES_PORT_OFFSET = 1;
  const LOAD = "lo9i:cards:load";
  const SAVE = "lo9i:cards:save";
  const RESET = "lo9i:cards:reset";
  // The widest a card can be, in columns (MAX_COLUMNS in core/home/model.py).
  const MAX_COLUMNS = 4;
  // The space between cards, and a column's least width.
  const GAP = 16;
  const COLUMN = 320;
  // How far a card's edge is pulled for it to take one more column, or one less: little, so it answers at once, and a card
  // by the page's right side, with hardly any room to pull, can grow too.
  const PULL = 12;
  // What the daemon takes (core/mcp/page_cards.py).
  const NAME = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
  const MAX_CARDS = 100;
  // How long the cards wait, unseen, for the saved layout, so they don't jump to it.
  const LOAD_WAIT_MS = 800;
  // Where the pointer holds a dragged card, from its corner.
  const HOLD = 16;
  // How tall the bar that shows where it goes is.
  const MARK = 4;
  // What in a title bar is pressed for itself, never to drag the card.
  const CONTROLS = "a, button, input, select, textarea, label, summary";
  // What the title bar makes room with (`Card.fit`): the search among a card's actions, what a title keeps of its words and may give up,
  // what a search box is still of use with, and what's no wider than the button that would hold it.
  const SEARCH = "input[type=search], .search, [data-search]";
  const TITLE = 100;
  const SLACK = 20;
  const SEARCHING = 120;
  const SMALL = 48;
  // The title bar's own buttons, and the space between what's in it, as CARD_STYLE has them.
  const BUTTON = 28;
  const SPACE = 6;

  const TEXTS = {
    en: {
      up: "Move up",
      down: "Move down",
      drag: "Drag to move it",
      collapse: (title) => `Collapse ${title}`,
      expand: (title) => `Expand ${title}`,
      full: "Full screen",
      restore: "Back to the page (Esc)",
      width: (title) => `Width of ${title}, in columns`,
      widthLeft: (title) => `Width of ${title} from its left edge, in columns`,
      resize: "Drag to make it wider or narrower",
      wider: "Drag to make it wider",
      narrower: "Drag to make it narrower",
      reset: "Use the original layout",
      search: "Search",
      more: "More",
    },
    es: {
      up: "Subir",
      down: "Bajar",
      drag: "Arrastra para moverla",
      collapse: (title) => `Contraer ${title}`,
      expand: (title) => `Expandir ${title}`,
      full: "Pantalla completa",
      restore: "Volver a la página (Esc)",
      width: (title) => `Ancho de ${title}, en columnas`,
      widthLeft: (title) => `Ancho de ${title} desde el borde izquierdo, en columnas`,
      resize: "Arrastra para hacerla más ancha o más angosta",
      wider: "Arrastra para hacerla más ancha",
      narrower: "Arrastra para hacerla más angosta",
      reset: "Usar la disposición original",
      search: "Buscar",
      more: "Más",
    },
  };
  const text = () => TEXTS[document.documentElement.lang.slice(0, 2)] ?? TEXTS.en;

  // Lucide's (lucide.dev, ISC), as the app's.
  const ICONS = {
    grip: '<circle cx="9" cy="12" r="1"/><circle cx="9" cy="5" r="1"/><circle cx="9" cy="19" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="15" cy="5" r="1"/><circle cx="15" cy="19" r="1"/>',
    up: '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>',
    down: '<path d="M12 5v14"/><path d="m19 12-7 7-7-7"/>',
    chevron: '<path d="m6 9 6 6 6-6"/>',
    full: '<path d="M15 3h6v6"/><path d="m21 3-7 7"/><path d="m3 21 7-7"/><path d="M9 21H3v-6"/>',
    restore: '<path d="m14 10 7-7"/><path d="M20 10h-6V4"/><path d="m3 21 7-7"/><path d="M4 14h6v6"/>',
    search: '<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>',
    more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    reset: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
  };
  const icon = (name, size) =>
    `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>`;

  // In the colors both the app and page.css name.
  const PARTS = `
* { box-sizing: border-box; }
[hidden] { display: none !important; }
button { display: inline-flex; flex: none; align-items: center; justify-content: center; width: 28px; height: 28px; margin: 0; padding: 0; border: 1px solid transparent; border-radius: 8px; background: none; color: var(--color-text-muted, #b6b9c0); font: inherit; cursor: pointer; }
button:hover:not(:disabled) { background: var(--color-bg-card-hover, transparent); border-color: var(--color-border, currentColor); color: var(--color-text-primary, inherit); }
button:focus-visible { outline: 2px solid color-mix(in srgb, var(--color-text-primary, #84878f) 40%, transparent); outline-offset: 1px; }
button:disabled { opacity: 0.5; cursor: default; }
`;
  const CARD_STYLE = `
:host { position: relative; display: block; min-width: 0; background: var(--surface-glass-bg); border: 1px solid var(--surface-glass-border); border-radius: var(--radius-lg, 16px); backdrop-filter: var(--surface-glass-blur); -webkit-backdrop-filter: var(--surface-glass-blur); box-shadow: var(--surface-glass-shadow); }
:host([flush]) { overflow: hidden; }
:host([hidden]) { display: none !important; }
/* Where the page limits its height, its content scrolls under its title bar. */
:host([scrolls]) { display: flex; flex-direction: column; }
:host([scrolls]) section { display: flex; flex-direction: column; min-height: 0; }
:host([scrolls]) header { flex: none; }
:host([scrolls]) .body { min-height: 0; overflow-y: auto; }
:host([scrolls]) .body ::slotted(*) { flex: none; }
/* Over the whole page, the app's sidebar included; dialogs still open above it. */
:host([maximized]) { position: fixed; inset: 12px; z-index: 60; overflow-y: auto; background: var(--surface-modal-bg); }
/* Always one line: the title and the page's actions, then the card's own tools at the far right. What doesn't fit beside
   the title is made to ('Card.fit', which says how in each action's data-fit). */
header { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: baseline; align-content: center; row-gap: 4px; min-height: 50px; padding: 10px 16px; }
.line { display: flex; align-items: center; justify-content: flex-end; gap: 6px; min-width: 0; }
/* As tall as the title, so the tools are level with it. */
.line::before, .tools::before { content: ""; width: 0; height: 22px; }
.line::before { margin-right: -6px; }
header.movable { cursor: grab; }
header.movable:active { cursor: grabbing; }
.lead { display: flex; flex: 1 1 0; align-items: center; gap: 4px; min-width: var(--lead, 0); }
.grip, .icon { display: inline-flex; flex: none; align-items: center; height: 22px; color: var(--color-text-faint, #84878f); }
.icon { color: var(--color-text-muted, #b6b9c0); }
.icon ::slotted(*) { margin-right: 4px; }
.toggle { width: 22px; height: 22px; color: var(--color-text-faint, #84878f); }
.toggle svg { transition: transform 0.12s ease; }
.toggle[aria-expanded="false"] svg { transform: rotate(-90deg); }
h2 { margin: 0; font-size: var(--font-size-md, 1rem); font-weight: 600; line-height: 22px; }
h2 { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.line > ::slotted(*) { order: 2; flex: none; max-width: 100%; white-space: nowrap; }
.line > ::slotted(:is(.pill, .count)) { order: 1; }
.find { order: 2; }
.find.set { color: var(--color-accent, #30d158); }
.more { order: 3; }
/* Short of room: a search box narrows, words are cut short, and what's tucked waits in the menu. */
.line > ::slotted([data-fit="search"]) { flex: 0 1 auto !important; min-width: 0 !important; }
.line > ::slotted([data-fit="cut"]) { flex: 0 1 auto !important; min-width: 0 !important; overflow: hidden !important; text-overflow: ellipsis; }
.line > ::slotted(.pill[data-fit="cut"]) { display: inline-block !important; }
.line > ::slotted([data-fit="tucked"]) { display: none !important; }
/* A search opened from its button takes the line until it's left. */
.line.finding { margin-block: -4px; }
.line.finding > :not(slot) { display: none; }
.line.finding > ::slotted(*) { display: none !important; }
.line.finding > ::slotted([data-fit="finding"]) { display: flex !important; flex: 1 !important; min-width: 0 !important; }
/* As wide as they'd be with all the room, to be measured. */
.measuring .lead, .measuring h2 { flex: none; width: max-content; min-width: 0; }
/* Over everything, and out of the card, which may clip what it holds. */
.menu { position: fixed; inset: auto; box-sizing: border-box; margin: 0; padding: 8px; border: 1px solid var(--surface-glass-border); border-radius: var(--radius-md, 12px); background: var(--color-bg-page); color: inherit; box-shadow: var(--shadow-modal, 0 8px 24px rgb(0 0 0 / 0.3)); }
.menu:popover-open { display: flex; flex-direction: column; align-items: flex-start; gap: 8px; }
.menu ::slotted(*) { flex-wrap: wrap !important; justify-content: flex-start !important; max-width: 100%; }
/* Under the title, as wide as the card, from where the title starts. */
.sub { grid-column: 1 / -1; min-width: 0; padding-left: 48px; }
.sub.beside-icon { padding-left: 74px; }
.tools { display: flex; align-items: center; margin-left: 4px; }
.move { display: flex; gap: 2px; }
.body { display: flex; flex-direction: column; gap: 10px; padding: 0 16px 14px; }
:host([flush]) .body { gap: 0; padding: 0; }
/* The browser's own margins go, for the gap; one the page sets stays. */
.body ::slotted(*), .sub ::slotted(*) { margin-block: 0; }
.resize { position: absolute; z-index: 2; top: 16px; bottom: 16px; right: 0; width: 10px; cursor: ew-resize; touch-action: none; outline: none; }
.resize.wider { cursor: e-resize; }
.resize.narrower { cursor: w-resize; }
.resize.left { right: auto; left: 0; }
.resize.left.wider { cursor: w-resize; }
.resize.left.narrower { cursor: e-resize; }
.resize::after { content: ""; position: absolute; top: 50%; right: 3px; width: 4px; height: 32px; transform: translateY(-50%); border-radius: 2px; background: var(--color-border, #84878f); opacity: 0; transition: opacity 0.12s ease; }
.resize.left::after { right: auto; left: 3px; }
:host([collapsed]) .resize { top: 0; bottom: 0; }
:host([collapsed]) .resize::after { height: 20px; }
:host(:hover) .resize::after, .resize:focus-visible::after, .resize.dragging::after { opacity: 1; }
.resize.dragging::after, .resize:focus-visible::after { background: var(--color-accent, #30d158); }
/* What moves it shows on hover or focus, so the cards read as content; the page's own actions too, with data-on-hover. */
@media (hover: hover) {
  /* Dragging is the pointer's way to move it: these leave the title the room, and go up to the edge that resizes it. */
  .tools { margin-right: -6px; }
  .move { flex-direction: column; gap: 0; }
  .move button { width: 20px; height: 14px; border-radius: 4px; }
  .move svg { width: 12px; height: 12px; }
  .tools, .line > ::slotted([data-on-hover]) { transition: opacity 0.12s ease; }
  /* The tools keep their room, so nothing beside them moves as they show. The page's leave it to the title until then. The
     keyboard still reaches them all. */
  :host(:not(:hover, :focus-within, [maximized])) .tools { opacity: 0; }
  :host(:not(:hover, :focus-within, [maximized])) .line:not(.measuring) > ::slotted([data-on-hover]) { width: 0 !important; min-width: 0 !important; margin-left: -6px !important; padding-inline: 0 !important; border-inline-width: 0 !important; overflow: hidden !important; opacity: 0; }
}
`;
  const CARD = `<style>${PARTS}${CARD_STYLE}</style><style></style>
<section>
  <header part="header">
    <div class="line">
      <div class="lead">
        <span class="grip" aria-hidden="true">${icon("grip", 14)}</span>
        <button type="button" class="toggle">${icon("chevron", 16)}</button>
        <span class="icon"><slot name="icon"></slot></span>
        <h2 part="title"><slot name="title"></slot></h2>
      </div>
      <button type="button" class="find" hidden>${icon("search", 14)}</button>
      <slot name="actions"></slot>
      <button type="button" class="more" popovertarget="menu" hidden>${icon("more", 16)}</button>
      <div class="menu" id="menu" popover><slot name="more"></slot></div>
    </div>
    <div class="tools">
      <span class="move"><button type="button" class="up">${icon("up", 16)}</button><button type="button" class="down">${icon("down", 16)}</button></span>
      <button type="button" class="full"></button>
    </div>
    <div class="sub"><slot name="sub"></slot></div>
  </header>
  <div class="body" part="body"><slot></slot></div>
</section>
<div class="resize" role="separator" aria-orientation="vertical" aria-valuemin="1" aria-valuemax="${MAX_COLUMNS}" tabindex="0"></div>
<div class="resize left" role="separator" aria-orientation="vertical" aria-valuemin="1" aria-valuemax="${MAX_COLUMNS}" tabindex="0"></div>`;

  // Each card right under the one above it: rows of one pixel, a card's rows being its height (masonry).
  const CARDS = `<style>${PARTS}
:host { display: block; min-width: 0; }
:host([hidden]) { display: none !important; }
:host([waiting]) { visibility: hidden; }
.grid { position: relative; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(${COLUMN}px, 100%), 1fr)); grid-auto-rows: 1px; gap: 0 ${GAP}px; align-items: start; reading-flow: grid-order; }
.mark { position: absolute; z-index: 3; height: ${MARK}px; border-radius: 2px; background: color-mix(in srgb, var(--glow, rgb(100, 155, 160)) 90%, transparent); pointer-events: none; }
.foot { margin-top: 12px; }
.foot button { gap: 6px; width: auto; height: auto; padding: 5px 10px; font-size: 0.75rem; font-weight: 600; }
</style>
<div class="width"></div>
<div class="grid"><slot></slot><div class="mark" hidden></div></div>
<div class="foot" hidden><button type="button">${icon("reset", 14)}<span></span></button></div>`;

  // --- Where each card goes ---

  /** The columns a card of `from` columns takes with an edge pulled `pulled` pixels outwards (inwards when negative), in a
   * grid of `column`-pixel columns `gap` apart, with `available` it can have: one as the pull starts, then one per column. */
  function pulledColumns(from, pulled, column, gap, available) {
    const past = Math.abs(pulled) - PULL;
    const by = past < 0 ? 0 : 1 + Math.floor(past / (column + gap));
    return Math.max(1, Math.min(from + Math.sign(pulled) * by, available, MAX_COLUMNS));
  }

  /** The columns a grid `width` pixels wide has room for, `gap` apart. Counted from its width: the tracks its style says
   * include the ones a card placed for a wider page still holds, so a page made narrower would never lose them. */
  function columnsThatFit(width, gap) {
    return Math.max(1, Math.floor((width + gap) / (COLUMN + gap)));
  }

  // Which column each card goes in, and how far down it, are two sums: the first takes the cards' whole heights, as if none
  // were collapsed, so collapsing or expanding one never sends another to a different column; only the second takes the
  // heights they have now, so what's under a collapsed card moves up. Once the user moved one, each keeps the column it was
  // left in, on a page with as many columns as that one had; on any other, the first sum places them, in their order.

  /** The column (from 0) each card goes in, the cards in their order: the one it was left in (`kept`, from 1), or else
   * where its columns' cards end highest, the leftmost of those. Each takes as many columns as it asks for (`spans`) that
   * the page has. `wholes` are their heights when expanded, 0 before they're measured. */
  function columnsIn(spans, wholes, available, gap, kept = []) {
    const ends = Array(Math.max(1, available)).fill(0);
    return spans.map((asked, i) => {
      const span = Math.min(asked, ends.length);
      const column = kept[i] ? Math.min(kept[i] - 1, ends.length - span) : highest(ends, span);
      below(ends, column, span, wholes[i], gap);
      return column;
    });
  }

  /** Each card's place, right under the one above it in the columns they go in, so no row is as tall as its tallest card. */
  function stacked(columns, spans, heights, available, gap) {
    const ends = Array(Math.max(1, available)).fill(0);
    return columns.map((column, i) => {
      const span = Math.min(spans[i], ends.length);
      return {
        column: column + 1,
        span,
        ...below(ends, column, span, heights[i], gap),
      };
    });
  }

  /** The rows a card takes under the ones placed in its columns, whose `ends` move past it. */
  function below(ends, column, span, height, gap) {
    const top = Math.max(...ends.slice(column, column + span));
    const rows = Math.max(1, Math.ceil(height ?? 0));
    ends.fill(top + rows + gap, column, column + span);
    return { row: top + 1, rows };
  }

  /** The first of the `span` columns where the cards placed end highest, the leftmost of those. */
  function highest(ends, span) {
    let best = 0;
    let bestTop = Infinity;
    for (let column = 0; column + span <= ends.length; column++) {
      const top = Math.max(...ends.slice(column, column + span));
      if (top < bestTop) [best, bestTop] = [column, top];
    }
    return best;
  }

  /** The column a placed card starts in once it takes `span` columns: resized by its left edge, the one that leaves the right
   * one where it is; by its right one, its own, or one before when it would go past the page's columns. */
  function startOf(place, span, side, available) {
    const start = side === "left" ? place.column + place.span - span : Math.min(place.column, available - span + 1);
    return Math.max(1, start);
  }

  const middle = (place) => place.row + place.rows / 2;
  const share = (a, b) => a.column < b.column + b.span && b.column < a.column + a.span;

  /** Where the `from`th card goes when it's put at `at` (a column, from 1, a row, and the columns it takes, or else the ones
   * it has), the cards placed as `placed`: in
   * that column, under the cards whose middle is above that row and above the others, every other card staying in its
   * column. Gives the cards' new `order` (their indexes, as they read: down the page, then across), the `columns` they go
   * in (from 0, by index), and the `mark` where it goes on the page as it is now, right under the lowest card above it
   * (row 1 at the top). null when that's where it is. */
  function putAt(placed, from, at, available, gap) {
    const { span = placed[from].span } = at;
    const column = Math.max(1, Math.min(at.column, available - span + 1));
    const spot = { column, span };
    // One above another in a column has its middle above too, so in this order each column's cards stay as they are.
    const others = placed.map((_, i) => i).filter((i) => i !== from);
    others.sort((a, b) => middle(placed[a]) - middle(placed[b]) || a - b);
    const above = others.filter((i) => middle(placed[i]) < at.row);
    const order = [...above, from, ...others.slice(above.length)];
    const columns = placed.map((place, i) => (i === from ? column : place.column) - 1);
    const next = [];
    stacked(
      order.map((i) => columns[i]),
      order.map((i) => (i === from ? span : placed[i].span)),
      order.map((i) => placed[i].rows),
      available,
      gap,
    ).forEach((place, k) => (next[order[k]] = place));
    if (next.every((place, i) => ["column", "span", "row"].every((is) => place[is] === placed[i][is]))) return null;
    order.sort((a, b) => next[a].row - next[b].row || next[a].column - next[b].column);
    const ends = above.filter((i) => share(placed[i], spot)).map((i) => placed[i].row + placed[i].rows + gap);
    return { order, columns, mark: { ...spot, row: Math.max(1, ...ends) } };
  }

  /** Where one place up (`by` -1) or down (1) from its own is for the `from`th card: over or under the next card in its
   * columns, or past the last, the end of the column before or the top of the one after. null when there's none. */
  function onePlace(placed, from, by, available) {
    const card = placed[from];
    const past = placed
      .filter((place, i) => i !== from && share(place, card))
      .map(middle)
      .filter((at) => (at - middle(card)) * by > 0);
    // Just past its middle.
    if (past.length) return { column: card.column, row: (by < 0 ? Math.max(...past) : Math.min(...past)) + by / 4 };
    const column = card.column + by;
    if (column < 1 || column + card.span - 1 > available) return null;
    return { column, row: by < 0 ? Infinity : 0 };
  }

  /** Every card known, in order: as saved, those that aren't on the page now included, so one that comes back (a list
   * that was empty) has its place; one never placed goes after the card the page has before it. */
  function orderOf(shown, saved) {
    const order = (saved ?? []).map((card) => card.id);
    shown.forEach((id, i) => {
      if (!order.includes(id)) order.splice(i ? order.indexOf(shown[i - 1]) + 1 : 0, 0, id);
    });
    return order;
  }

  /** `order` with the cards shown in their new order, in the places they had; the others stay where they are. */
  function reordered(order, shown) {
    const next = [...shown];
    return order.map((id) => (shown.includes(id) ? next.shift() : id));
  }

  /** The columns a card asks for: what the user gave it, else its `columns` attribute: a number, "full" for the whole
   * width, "half" for half the columns there are or "rest" for all but one, which a card of one column beside it takes (the
   * whole width where there are only two); one without it. */
  function columnsOf(columns, asked, available) {
    if (columns) return columns;
    if (asked === "full") return available;
    if (asked === "rest") return available > 2 ? available - 1 : available;
    if (asked === "half") return Math.max(1, Math.floor(available / 2));
    return Math.max(1, Number.parseInt(asked, 10) || 1);
  }

  // --- A card collapsed or expanded stays under the pointer ---

  /** Does `change`, which collapses or expands `card`, with its title bar staying where it is on the screen: the page is
   * scrolled by what's above it that changed too, and never pulled down by being shorter than where it's scrolled to. */
  function inPlace(card, change) {
    const scroller = scrollerOf(card);
    const top = card.getBoundingClientRect().top;
    // The browser's own way to hold a page still may follow another card, one that moves.
    scroller.style.overflowAnchor = "none";
    change();
    const to = scroller.scrollTop + card.getBoundingClientRect().top - top;
    Room.of(scroller).reach(to);
    if (Math.abs(scroller.scrollTop - to) >= 1) scroller.scrollTop = to;
    requestAnimationFrame(() => requestAnimationFrame(() => (scroller.style.overflowAnchor = "")));
  }

  /** What scrolls `el`: a part of the page, or else the page. */
  function scrollerOf(el) {
    for (let at = el.parentElement; at && at !== document.body; at = at.parentElement) {
      if (at.scrollHeight > at.clientHeight && /auto|scroll/.test(getComputedStyle(at).overflowY)) return at;
    }
    return document.scrollingElement ?? document.documentElement;
  }

  /** The empty room kept at the end of what scrolls while it's scrolled past its content, which got shorter. It goes as
   * the user scrolls back up. */
  class Room {
    static byScroller = new WeakMap();

    static of(scroller) {
      if (!Room.byScroller.has(scroller)) Room.byScroller.set(scroller, new Room(scroller));
      return Room.byScroller.get(scroller);
    }

    constructor(scroller) {
      this.scroller = scroller;
      this.extra = 0;
      this.own = 0;
      this.trim = () => this.fit(this.scroller.scrollTop);
      // The page's own scrolling is heard on the document.
      this.heard = scroller.contains(document.body) ? document : scroller;
    }

    /** Lets it be scrolled `to` there, with no more room than that takes. */
    reach(to) {
      // The first pixels may only fill a page shorter than the window, so what's still short is added again.
      for (let tries = 0; tries < 5 && this.spare(to) < 0; tries++) this.give(this.extra - this.spare(to));
      this.fit(to);
    }

    fit(to) {
      const spare = this.spare(to);
      if (this.extra > 0 && spare > 0) this.give(Math.max(0, this.extra - spare));
    }

    /** The pixels left under the window once scrolled `to` there, less than none when it can't be. */
    spare(to) {
      return Math.floor(this.scroller.scrollHeight - this.scroller.clientHeight - to);
    }

    give(extra) {
      const { style } = this.scroller;
      if (this.extra === 0) {
        this.own = Number.parseFloat(getComputedStyle(this.scroller).paddingBottom) || 0;
        this.heard.addEventListener("scroll", this.trim, { passive: true });
      }
      this.extra = extra;
      style.paddingBottom = extra ? `${this.own + extra}px` : "";
      if (!extra) this.heard.removeEventListener("scroll", this.trim);
    }
  }

  function webAppOrigin() {
    const port = Number(location.port || (location.protocol === "https:" ? 443 : 80)) - PAGES_PORT_OFFSET;
    return `${location.protocol}//${location.host.replace(/:\d+$/, "")}:${port}`;
  }

  // --- The layouts ---

  /** How the user laid out the cards of a `key`: every <lo9i-cards> with it on the page shares it, also one the page
   * draws later. Without a key, the one given by whoever has the cards (`layout`). */
  class Layout {
    static byKey = new Map();

    static of(key) {
      if (!NAME.test(key)) throw new Error(`lo9i cards: ${key} isn't a key`);
      if (!Layout.byKey.has(key)) Layout.byKey.set(key, new Layout(key));
      return Layout.byKey.get(key);
    }

    constructor(key = null) {
      this.key = key;
      this.origin = webAppOrigin();
      // The user's layout, [{id, columns, collapsed, column, of_columns}]; null for the page's own.
      this.saved = null;
      this.touched = false;
      this.users = new Set();
      this.waiting = key !== null && window.parent !== window;
      if (!this.waiting) return;
      addEventListener("message", (event) => this.heard(event));
      this.tell({ type: LOAD, key });
      setTimeout(() => this.waiting && this.show(), LOAD_WAIT_MS);
    }

    tell(message) {
      if (this.key !== null && window.parent !== window) window.parent.postMessage(message, this.origin);
    }

    heard(event) {
      if (event.source !== window.parent || event.origin !== this.origin || event.data?.key !== this.key) return;
      const { type, cards } = event.data;
      if (type === RESET) this.saved = null;
      // One that comes after the user already moved something is out of date.
      else if (type === LOAD && !this.touched) this.saved = Array.isArray(cards) ? cards : null;
      else return;
      this.show();
    }

    show() {
      this.waiting = false;
      this.changed();
    }

    changed() {
      for (const user of this.users) user.layOut();
    }

    /** What the user gave a card: its width, whether it's collapsed, and the column it was left in (`column`, from 1) on a
     * page of `of_columns`. */
    given(id) {
      return this.saved?.find((card) => card.id === id);
    }

    /** The cards in `order`, with what `changes` gives some of them (`columns`, `collapsed`, `column`), saved. Past the
     * most the daemon takes, only those of `shown`. */
    keep(order, changes, shown) {
      const cards = order.map((id) => ({ id, columns: 0, collapsed: false, ...this.given(id), ...changes[id] }));
      this.saved = cards.length > MAX_CARDS ? cards.filter((card) => shown.has(card.id)).slice(0, MAX_CARDS) : cards;
      this.touched = true;
      this.changed();
      this.tell({ type: SAVE, key: this.key, cards: this.saved });
    }

    /** Back to the page's own. The app around it asks first, in its own dialog, and answers with the same once done. */
    reset() {
      if (window.parent !== window) return this.tell({ type: RESET, key: this.key });
      this.saved = null;
      this.changed();
    }
  }

  // What's on the page, drawn again when the app's language changes.
  const shown = new Set();
  new MutationObserver(() => shown.forEach((el) => el.layOut())).observe(document.documentElement, {
    attributeFilter: ["lang"],
  });

  // --- The card ---

  /** A card, named by its `name` in the <lo9i-cards> that places it. It's one feature with its grid: anywhere else it's
   * said to be a mistake. */
  class Card extends HTMLElement {
    static observedAttributes = ["name", "heading", "columns", "full-screen", "maximized", "collapsed"];

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = CARD;
      const [, place] = root.querySelectorAll("style");
      const part = (selector) => root.querySelector(selector);
      // `place`: where it goes, as a rule here rather than on the card, whose own style the page may draw again.
      this.parts = {
        place,
        body: part(".body"),
        edge: part(".resize:not(.left)"),
        full: part(".full"),
        grip: part(".grip"),
      };
      Object.assign(this.parts, { header: part("header"), move: part(".move"), toggle: part(".toggle") });
      Object.assign(this.parts, {
        up: part(".up"),
        down: part(".down"),
        section: part("section"),
        title: part('[name="title"]'),
        icon: part('[name="icon"]'),
        left: part(".resize.left"),
        sub: part(".sub"),
        line: part(".line"),
        lead: part(".lead"),
        find: part(".find"),
        more: part(".more"),
        menu: part(".menu"),
      });
      // Its search is open over the title, or its menu is: what's in the title bar stays as it is until then.
      this.using = false;
      this.leave = () => this.parts.menu.hidePopover();
      this.changes = new MutationObserver(() => refit(this));
      this.placed = null;
      // Its height on the page, and the one it has there expanded.
      this.tall = 0;
      this.whole = 0;
      this.peeking = false;
      this.listen();
    }

    listen() {
      const { header, toggle, up, down, full, edge, left } = this.parts;
      toggle.onclick = () => this.fold(!this.hasAttribute("collapsed"));
      up.onclick = () => this.grid?.moveBy(this.name, -1);
      down.onclick = () => this.grid?.moveBy(this.name, 1);
      full.onclick = () => this.toggleAttribute("maximized");
      // Its title bar drags it, but not from a button or a field in it.
      header.addEventListener("pointerdown", (e) => {
        const path = e.composedPath();
        const pressed = path.slice(0, path.indexOf(header));
        header.draggable = this.movable && !pressed.some((el) => el.matches?.(CONTROLS));
      });
      header.addEventListener("dragstart", (e) => e.composedPath()[0] === header && this.grid?.dragStart(e, this));
      for (const [handle, side] of [
        [edge, "right"],
        [left, "left"],
      ]) {
        handle.addEventListener("pointerdown", (e) => this.grid?.resizeStart(e, this.name, side));
        handle.addEventListener("keydown", (e) => this.grid?.resizeBy(e, this.name, side));
      }
      for (const slot of this.shadowRoot.querySelectorAll(".lead slot, .sub slot"))
        slot.addEventListener("slotchange", () => this.draw());
      this.listenToActions();
      // A title cut short says the whole of it.
      const cut = this.parts.title.parentElement;
      cut.addEventListener("pointerenter", () => (cut.title = cut.scrollWidth > cut.clientWidth ? this.words : ""));
      // Its own scrolling (`scrolls`) isn't heard outside it: it's said again on the card, for a list that loads as it's scrolled.
      this.parts.body.addEventListener("scroll", () => this.dispatchEvent(new Event("scroll")));
    }

    /** What the title bar made room with: its search and its menu. */
    listenToActions() {
      const { line, find, menu } = this.parts;
      for (const name of ["title", "actions"])
        this.shadowRoot.querySelector(`[name="${name}"]`).addEventListener("slotchange", () => this.watch());
      find.onclick = () => this.search(true);
      line.addEventListener("focusout", (e) => {
        const box = e.target.closest?.('[data-fit="finding"]');
        if (box && !box.contains(e.relatedTarget)) this.search(false);
      });
      line.addEventListener("keydown", (e) => {
        if (e.key !== "Escape" || !line.classList.contains("finding")) return;
        // Not for the box, which would be emptied, nor for a card full screen.
        e.preventDefault();
        this.search(false);
        find.focus();
      });
      menu.addEventListener("beforetoggle", (e) => this.unfold(e.newState === "open"));
      menu.addEventListener("click", (e) => e.target.closest("a, button") && this.leave());
      line.addEventListener("pointerover", (e) => sayWhole(e.target));
    }

    get actions() {
      return [...this.children].filter((el) => el.slot === "actions" || el.slot === "more");
    }

    /** Fits its title bar again when what's in it changes. */
    watch() {
      this.changes.disconnect();
      const seen = { subtree: true, childList: true, characterData: true, attributeFilter: ["hidden"] };
      for (const el of this.children) if (el.slot === "title" || el.slot === "actions") this.changes.observe(el, seen);
      refit(this);
    }

    /** Its search, from its button: over the title while it has the focus. What's searched stays, and marks the button. */
    search(open) {
      const { line } = this.parts;
      const box = this.actions.find((el) => el.matches(SEARCH));
      if (!box || open === line.classList.contains("finding")) return;
      this.using = open;
      line.classList.toggle("finding", open);
      box.dataset.fit = open ? "finding" : "tucked";
      if (open) field(box).focus();
      else refit(this);
    }

    /** Its menu, under its button: what's tucked shows there while it's open. */
    unfold(open) {
      const { more, menu } = this.parts;
      this.using = open;
      for (const el of this.actions)
        if (el.dataset.fit === "tucked" && !el.matches(SEARCH)) el.slot = open ? "more" : "actions";
      // It would stay where it is as the page scrolls.
      if (!open) {
        removeEventListener("scroll", this.leave, { capture: true });
        return refit(this);
      }
      addEventListener("scroll", this.leave, { capture: true });
      const { top, bottom, right } = more.getBoundingClientRect();
      const { clientWidth: wide, clientHeight: tall } = document.documentElement;
      const below = bottom < tall - 200;
      Object.assign(menu.style, {
        right: `${Math.max(12, wide - right)}px`,
        maxWidth: `${Math.min(320, right - 12)}px`,
        top: below ? `${bottom + 4}px` : "auto",
        bottom: below ? "auto" : `${tall - top + 4}px`,
      });
    }

    /** Makes the title bars of `cards` one line each: all are measured at once, so the page is laid out once. */
    static fit(cards) {
      for (const card of cards) {
        card.parts.line.classList.add("measuring");
        for (const el of card.actions) delete el.dataset.fit;
      }
      const sizes = cards.map((card) => card.sizes());
      cards.forEach((card, i) => card.makeRoom(sizes[i]));
    }

    /** How wide the title bar is, and what's in it with all the room. */
    sizes() {
      const { line, lead, title } = this.parts;
      const words = widthOf(title.parentElement);
      const kept = Number.parseFloat(getComputedStyle(this).getPropertyValue("--card-title-room")) || TITLE;
      const actions = this.actions.map((el) => ({ el, width: widthOf(el) })).filter(({ width }) => width > 0);
      return { room: line.clientWidth, title: widthOf(lead) - words + Math.min(words, kept), actions };
    }

    /** The title keeps its room (--card-title-room of its words). For the rest to fit beside it, in this order: the search
     * box narrows, then it's a button; the controls go in the menu, the first ones first, as the last is the main one;
     * and words are cut short. */
    makeRoom({ room, title, actions }) {
      const { line, find, more } = this.parts;
      let over = actions.reduce((sum, { width }) => sum + width + SPACE, title) - room;
      const search = actions.find(({ el }) => el.matches(SEARCH));
      find.hidden = !search || over <= Math.max(0, search.width - SEARCHING);
      if (search) search.el.dataset.fit = find.hidden ? "search" : "tucked";
      if (search) over -= find.hidden ? Math.max(0, over) : search.width - BUTTON;
      more.hidden = true;
      const controls = actions.filter(({ el, width }) => el !== search?.el && width > SMALL && hasControls(el));
      for (const { el, width } of controls) {
        if (over <= 0) break;
        if (more.hidden) over += BUTTON + SPACE;
        more.hidden = false;
        el.dataset.fit = "tucked";
        over -= width + SPACE;
      }
      if (over > 0) for (const { el } of actions) if (el !== search?.el && !hasControls(el)) el.dataset.fit = "cut";
      if (search) this.nameSearch(field(search.el));
      // The title gives a little too, so a word isn't cut for a few pixels.
      line.style.setProperty("--lead", `${title - Math.min(SLACK, Math.max(0, over))}px`);
      line.classList.remove("measuring");
    }

    nameSearch(input) {
      const { find } = this.parts;
      const says = input.getAttribute("aria-label") || input.placeholder || text().search;
      find.classList.toggle("set", input.value !== "");
      named(find, input.value ? `${says}: ${input.value}` : says);
    }

    get name() {
      return this.getAttribute("name") ?? "";
    }

    /** The <lo9i-cards> it's in, null anywhere else. */
    get grid() {
      return this.parentElement?.localName === "lo9i-cards" ? this.parentElement : null;
    }

    get movable() {
      return this.grid !== null && !this.hasAttribute("maximized");
    }

    /** Measures cards as they are on the page and as they'd be expanded, all at once, so the page is laid out twice at
     * most. One full screen keeps the heights it had there, so the others stay where they are. */
    static measure(cards) {
      const there = cards.filter((card) => !card.hasAttribute("maximized"));
      for (const card of there) card.whole = card.tall = card.offsetHeight;
      const folded = there.filter((card) => card.hasAttribute("collapsed"));
      for (const card of folded) card.peek(true);
      for (const card of folded) card.whole = card.offsetHeight;
      for (const card of folded) card.peek(false);
    }

    /** Expanded only to be measured, never drawn so. */
    peek(open) {
      this.peeking = true;
      this.toggleAttribute("collapsed", !open);
      this.parts.body.hidden = !open;
      this.peeking = false;
    }

    /** Its title in words. */
    get words() {
      const said =
        this.getAttribute("heading") ??
        this.parts.title
          .assignedNodes()
          .map((node) => node.textContent)
          .join(" ");
      return said.trim().replace(/\s+/g, " ");
    }

    /** What it's called by in its buttons. */
    get label() {
      return this.words.slice(0, 80);
    }

    connectedCallback() {
      addEventListener("keydown", this);
      shown.add(this);
      if (!this.grid)
        console.error("lo9i cards: a <lo9i-card> goes right in a <lo9i-cards> (docs/page-cards.md)", this);
      this.draw();
      widths.observe(this.parts.line);
      this.watch();
    }

    disconnectedCallback() {
      removeEventListener("keydown", this);
      shown.delete(this);
      widths.unobserve(this.parts.line);
      this.changes.disconnect();
      removeEventListener("scroll", this.leave, { capture: true });
    }

    attributeChangedCallback(name) {
      if (!this.isConnected || this.peeking) return;
      this.draw();
      // As the page's elements become cards, their grid isn't one yet: it finds them once it is.
      if (name !== "heading" && name !== "collapsed") this.grid?.find?.();
    }

    /** Esc gives the page back, unless what has the focus took it or a dialog is open, which it closes. */
    handleEvent(e) {
      if (e.key !== "Escape" || e.defaultPrevented || !this.hasAttribute("maximized")) return;
      if (!document.querySelector('[role="dialog"], dialog[open]')) this.removeAttribute("maximized");
    }

    fold(collapsed) {
      inPlace(this, () => {
        this.grid.hold();
        this.grid.keep(this.grid.order(), { [this.name]: { collapsed } });
      });
    }

    layOut() {
      this.draw();
    }

    /** Where its grid puts it: `{at, column, span, row, rows, available, first, last, dragging}`, the edge
     * it's `dragging` by, if any. */
    put(placed) {
      this.placed = placed;
      const { at, column, span, row, rows, dragging } = placed;
      const rule = `:host { order: ${at}; grid-column: ${column} / span ${span}; grid-row: ${row} / span ${rows};${dragging ? " z-index: 2;" : ""} }`;
      if (this.parts.place.textContent !== rule) this.parts.place.textContent = rule;
      this.draw();
    }

    /** Its title bar and its edges as it is now. */
    draw() {
      const { section, title, body, grip, move, toggle, up, down, full, more, header, icon: before, sub } = this.parts;
      const says = text();
      const heading = this.getAttribute("heading") ?? "";
      if (title.textContent !== heading) {
        title.textContent = heading;
        refit(this);
      }
      const maximized = this.hasAttribute("maximized");
      const collapsed = this.hasAttribute("collapsed");
      section.setAttribute("aria-label", this.label);
      header.classList.toggle("movable", this.movable);
      sub.hidden = !sub.firstElementChild.assignedElements().length;
      sub.classList.toggle("beside-icon", before.assignedElements().length > 0);
      body.hidden = collapsed && !maximized;
      grip.hidden = move.hidden = !this.movable;
      grip.title = says.drag;
      toggle.hidden = maximized || !this.grid;
      toggle.setAttribute("aria-expanded", String(!collapsed));
      named(toggle, says[collapsed ? "expand" : "collapse"](this.label));
      named(more, says.more);
      named(up, says.up);
      named(down, says.down);
      [up.disabled, down.disabled] = [this.placed?.first === true, this.placed?.last === true];
      full.hidden = !this.hasAttribute("full-screen");
      full.parentElement.hidden = move.hidden && full.hidden;
      full.setAttribute("aria-pressed", String(maximized));
      named(full, says[maximized ? "restore" : "full"]);
      if (full.dataset.shows !== String(maximized)) full.innerHTML = icon(maximized ? "restore" : "full", 16);
      full.dataset.shows = String(maximized);
      this.drawEdges(says);
    }

    /** Its edges, each while it has a way to go: the right one takes columns after the card, or before it at the end of the
     * page; the left one, those before it, the right one staying where it is. */
    drawEdges(says) {
      const { edge, left } = this.parts;
      const { column = 1, span = 1, available = 1, dragging = "" } = this.placed ?? {};
      const label = this.label;
      this.drawEdge(edge, says, { name: says.width(label), span, most: available, dragging: dragging === "right" });
      const most = column + span - 1;
      this.drawEdge(left, says, { name: says.widthLeft(label), span, most, dragging: dragging === "left" });
    }

    /** An edge says which ways it can go, for a card that can take `most` columns with it. A focusable separator is a widget
     * (ARIA's window splitter): dragged, or resized with its arrow keys. */
    drawEdge(edge, says, { name, span, most, dragging }) {
      const widens = span < Math.min(most, MAX_COLUMNS);
      edge.hidden = !this.movable || (!dragging && !widens && span === 1);
      const way = widens ? (span === 1 ? "wider" : "resize") : "narrower";
      edge.setAttribute("aria-label", name);
      edge.setAttribute("aria-valuenow", span);
      edge.title = says[way];
      edge.classList.toggle("wider", way === "wider" && !dragging);
      edge.classList.toggle("narrower", way === "narrower" && !dragging);
      edge.classList.toggle("dragging", dragging);
    }
  }

  // The cards whose title bar is fitted again, together, before they're drawn.
  const unfit = new Set();
  function refit(card) {
    if (!unfit.size) queueMicrotask(fitAll);
    unfit.add(card);
  }
  function fitAll() {
    const cards = [...unfit].filter((card) => card.isConnected && !card.using);
    unfit.clear();
    Card.fit(cards);
  }
  const widths = new ResizeObserver((entries) => entries.forEach(({ target }) => refit(target.getRootNode().host)));
  document.fonts?.ready.then(() => shown.forEach((el) => el instanceof Card && refit(el)));

  const widthOf = (el) => Math.ceil(el.getBoundingClientRect().width);
  const field = (box) => (box.matches("input") ? box : box.querySelector("input"));
  const hasControls = (el) => el.matches(CONTROLS) || el.querySelector(CONTROLS) !== null;

  /** Words cut short in a title bar say the whole of them, unless they say something else already. */
  const whole = new WeakSet();
  function sayWhole(el) {
    if (el.matches("input, select, slot") || (el.title && !whole.has(el))) return;
    if (el.scrollWidth <= el.clientWidth) return whole.has(el) && el.removeAttribute("title");
    whole.add(el);
    el.title = el.textContent.trim().replace(/\s+/g, " ");
  }

  function named(button, name) {
    button.title = name;
    button.setAttribute("aria-label", name);
  }

  // --- The grid ---

  /** The grid of cards: its children <lo9i-card name="…">. Its layout is its `key`'s, kept by the web app, or the one given
   * as its `layout` property (null for the page's own, undefined until it's known), whose owner saves what each
   * `layoutchange` event carries (`detail`, every card in order) and goes back to the page's own on `layoutreset`. */
  class Cards extends HTMLElement {
    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = CARDS;
      this.box = root.querySelector(".grid");
      // As wide as the grid and with no height, so placing the cards isn't heard as a change of size.
      this.wide = root.querySelector(".width");
      this.mark = root.querySelector(".mark");
      this.foot = root.querySelector(".foot");
      this.cards = new Map();
      this.owned = null;
      this.arranged = null;
      this.resizing = null;
      this.dragged = null;
      // The column each card was given, and for which cards, widths and columns; held once the user pressed something in one.
      this.picked = { to: "", columns: [] };
      this.held = false;
      this.sizes = new ResizeObserver(() => this.layOut());
      root.querySelector("slot").addEventListener("slotchange", () => this.find());
      this.foot.querySelector("button").onclick = () => this.reset();
      // What the user presses in a card stays where it is, also when it changes how tall the card is.
      for (const type of ["pointerdown", "keydown"]) this.addEventListener(type, () => this.hold(), { capture: true });
    }

    get layout() {
      return this.arranged?.saved ?? null;
    }

    set layout(cards) {
      this.owned ??= new Layout();
      this.owned.saved = cards ?? null;
      this.owned.waiting = cards === undefined;
      if (!this.isConnected) return;
      this.follow(this.owned);
      this.layOut();
    }

    connectedCallback() {
      const key = this.getAttribute("key");
      if (!key && !this.owned) console.error("lo9i cards: a <lo9i-cards> needs a key, or its layout", this);
      this.follow(this.owned ?? (key ? Layout.of(key) : (this.arranged ?? new Layout())));
      for (const type of DRAG) addEventListener(type, this);
      // The page may draw a card again while its edge is dragged, so the page follows the pointer, not the edge.
      for (const type of POINTER) addEventListener(type, this);
      shown.add(this);
      this.find();
      this.arranged.changed();
    }

    disconnectedCallback() {
      for (const type of [...DRAG, ...POINTER]) removeEventListener(type, this);
      shown.delete(this);
      this.sizes.disconnect();
      this.arranged.users.delete(this);
      this.arranged.changed();
    }

    follow(layout) {
      if (this.arranged !== layout) this.arranged?.users.delete(this);
      this.arranged = layout;
      layout.users.add(this);
    }

    handleEvent(e) {
      if (e.type === "dragend") this.dragEnd();
      else if (e.type === "dragover") this.dragOver(e);
      else if (e.type === "drop") this.drop(e);
      else if (e.type === "pointermove") this.resizeTo(e);
      else this.resizeEnd(e, e.type === "pointerup");
    }

    /** Its cards as they are on the page now. */
    find() {
      const found = [...this.children].filter((el) => el.localName === "lo9i-card" && NAME.test(el.name ?? ""));
      this.cards = new Map(found.map((card) => [card.name, card]));
      this.sizes.disconnect();
      if (!this.isConnected) return;
      this.sizes.observe(this.wide);
      for (const card of this.cards.values()) this.sizes.observe(card);
      this.layOut();
    }

    /** The columns there are, and how wide each is. */
    page() {
      const width = this.clientWidth;
      const available = columnsThatFit(width, GAP);
      return { available, column: (width - GAP * (available - 1)) / available };
    }

    order() {
      return orderOf([...this.cards.keys()], this.arranged.saved);
    }

    /** Keeps each card in its column from now on, also when what's in one is drawn again taller or shorter, until the
     * cards, their order, their widths or the page's columns change. In every grid with its layout, whose cards fold with it. */
    hold() {
      for (const user of this.arranged?.users ?? []) user.held = true;
    }

    /** The column (from 0) each card goes in. */
    columnsFor(ids, spans, wholes, available) {
      const kept = ids.map((id) => {
        const { column = 0, of_columns } = this.arranged.given(id) ?? {};
        return of_columns === available ? column : 0;
      });
      const to = JSON.stringify([available, ids, spans, kept]);
      if (this.held && this.picked.to === to) return this.picked.columns;
      this.held = false;
      const columns = columnsIn(spans, wholes, available, GAP, kept);
      this.picked = { to, columns };
      return columns;
    }

    /** The cards on the page in their order, with the columns each asks for and its place. */
    laid() {
      const { available } = this.page();
      const ids = this.order().filter((id) => this.cards.has(id) && !this.cards.get(id).hidden);
      const asked = (id) =>
        columnsOf(this.arranged.given(id)?.columns, this.cards.get(id).getAttribute("columns"), available);
      const cards = ids.map((id) => this.cards.get(id));
      Card.measure(cards);
      const spans = ids.map(asked);
      const wholes = cards.map((card) => card.whole);
      const columns = this.columnsFor(ids, spans, wholes, available);
      const heights = cards.map((card) => card.tall);
      return { available, ids, spans, placed: stacked(columns, spans, heights, available, GAP) };
    }

    layOut() {
      if (!this.isConnected) return;
      for (const [id, card] of this.cards)
        card.toggleAttribute("collapsed", this.arranged.given(id)?.collapsed === true);
      const { available, ids, placed } = this.laid();
      placed.forEach((place, i) => {
        const at = this.resizing?.id === ids[i] ? this.resizing : null;
        const span = at?.to ?? place.span;
        const column = at ? startOf(place, span, at.side, available) : place.column;
        const [first, last] = [-1, 1].map((by) => onePlace(placed, i, by, available) === null);
        this.cards.get(ids[i]).put({
          ...place,
          first,
          last,
          at: i,
          column,
          span,
          available,
          dragging: at?.side ?? "",
        });
      });
      this.toggleAttribute("waiting", this.arranged.waiting);
      this.drawFoot();
    }

    /** Under the last grid with this layout, while the user has one of their own: the way back to the page's. */
    drawFoot() {
      const { saved, users } = this.arranged;
      const follows = (other) => this.compareDocumentPosition(other) & Node.DOCUMENT_POSITION_FOLLOWING;
      const last = ![...users].some((other) => other !== this && follows(other));
      this.foot.hidden = !saved || !last;
      this.foot.querySelector("span").textContent = text().reset;
    }

    // --- What the user changes ---

    /** Whoever gave the layout asks the user and goes back to the page's own; else the layout does. */
    reset() {
      if (this.owned) this.dispatchEvent(new CustomEvent("layoutreset"));
      else this.arranged.reset();
    }

    keep(order, changes = {}) {
      this.arranged.keep(order, changes, this.cards);
      this.dispatchEvent(new CustomEvent("layoutchange", { detail: this.arranged.saved }));
    }

    moveBy(id, by) {
      const laid = this.laid();
      const from = laid.ids.indexOf(id);
      const at = from < 0 ? null : onePlace(laid.placed, from, by, laid.available);
      if (at) this.move(laid, putAt(laid.placed, from, at, laid.available, GAP));
    }

    /** Keeps the cards as `put` (putAt) has them, each in its column from now on. On a page of one column only their order
     * changes, so the columns they have on a wider one stay. `changes` are what else changed in them. */
    move({ ids, available }, put, changes = {}) {
      if (!put) return;
      const kept = ids.map((id, i) => [id, { column: put.columns[i] + 1, of_columns: available, ...changes[id] }]);
      const next = put.order.map((i) => ids[i]);
      this.keep(reordered(this.order(), next), available > 1 ? Object.fromEntries(kept) : {});
    }

    /** The columns a card takes now, and the `most` it can with that edge: from the left one, those up to its right one. */
    spanOf(id, side) {
      const { available, ids, placed } = this.laid();
      const { column, span } = placed[ids.indexOf(id)];
      return { span, most: Math.min(side === "left" ? column + span - 1 : available, MAX_COLUMNS) };
    }

    resize(id, to, side) {
      const { span, most } = this.spanOf(id, side);
      if (to < 1 || to > most || to === span) return;
      if (side === "left") this.resizeLeft(id, to);
      else this.keep(this.order(), { [id]: { columns: to } });
    }

    /** Its right edge and every other card's column stay: it's put where it is, starting in another column. */
    resizeLeft(id, to) {
      const laid = this.laid();
      const from = laid.ids.indexOf(id);
      const place = laid.placed[from];
      const at = { column: startOf(place, to, "left", laid.available), row: place.row, span: to };
      this.move(laid, putAt(laid.placed, from, at, laid.available, GAP), { [id]: { columns: to } });
    }

    /** The arrows move the edge their way. */
    resizeBy(e, id, side) {
      const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!by) return;
      e.preventDefault();
      this.resize(id, this.spanOf(id, side).span + (side === "left" ? -by : by), side);
    }

    resizeStart(e, id, side) {
      if (e.button !== 0) return;
      e.preventDefault();
      // Outside the page's frame too; the root stays when the page draws its cards again.
      const root = document.documentElement;
      root.setPointerCapture(e.pointerId);
      Object.assign(root.style, { cursor: "ew-resize", userSelect: "none" });
      const { span, most } = this.spanOf(id, side);
      this.resizing = { id, side, pointer: e.pointerId, x: e.clientX, from: span, most, to: span };
      this.layOut();
    }

    resizeTo(e) {
      const at = this.resizing;
      if (at?.pointer !== e.pointerId) return;
      const pulled = at.side === "left" ? at.x - e.clientX : e.clientX - at.x;
      const to = pulledColumns(at.from, pulled, this.page().column, GAP, at.most);
      if (to === at.to) return;
      at.to = to;
      this.layOut();
    }

    resizeEnd(e, done) {
      const was = this.resizing;
      if (was?.pointer !== e.pointerId) return;
      Object.assign(document.documentElement.style, { cursor: "", userSelect: "" });
      this.resizing = null;
      if (done && this.cards.has(was.id)) this.resize(was.id, was.to, was.side);
      this.layOut();
    }

    dragStart(e, card) {
      this.dragged = card.name;
      // Some browsers drag only what carries data.
      e.dataTransfer.setData("application/x-lo9i-card", card.name);
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setDragImage(card, HOLD, HOLD);
    }

    dragEnd() {
      this.dragged = null;
      this.mark.hidden = true;
    }

    /** Where the dragged card goes if dropped where the pointer is, with the cards as they're `laid`: over the card there
     * from its upper half, under it from its lower one, and in the space under a column's last card, at its end. */
    dropAt(e, laid) {
      const from = laid.ids.indexOf(this.dragged);
      if (from < 0) return null;
      const box = this.box.getBoundingClientRect();
      const column = Math.floor((e.clientX - box.left) / (this.page().column + GAP)) + 1;
      const at = { column, row: e.clientY - box.top + 1 };
      return putAt(laid.placed, from, at, laid.available, GAP);
    }

    /** The grid, and what's under it down to the end of the window, for the end of its longest column; never another grid. */
    takes(e) {
      if (this.dragged === null) return false;
      const box = this.box.getBoundingClientRect();
      const other = e.composedPath().some((el) => el !== this && el.localName === "lo9i-cards");
      return !other && e.clientX >= box.left && e.clientX <= box.right && e.clientY >= box.top;
    }

    dragOver(e) {
      const taken = this.takes(e);
      if (taken) e.preventDefault();
      const mark = taken ? this.dropAt(e, this.laid())?.mark : null;
      this.mark.hidden = !mark;
      if (!mark) return;
      // A bar as wide as the card will be, in the gap over where its top goes.
      const { column } = this.page();
      Object.assign(this.mark.style, {
        left: `${(mark.column - 1) * (column + GAP)}px`,
        width: `${mark.span * (column + GAP) - GAP}px`,
        top: `${mark.row - 1 - (GAP + MARK) / 2}px`,
      });
    }

    drop(e) {
      if (!this.takes(e)) return;
      e.preventDefault();
      const laid = this.laid();
      const put = this.dropAt(e, laid);
      this.dragEnd();
      this.move(laid, put);
    }
  }
  const DRAG = ["dragover", "drop", "dragend"];
  const POINTER = ["pointermove", "pointerup", "pointercancel"];
  // For its tests (clients/web/src/lib/card.test.ts).
  Cards.sums = {
    columnsIn,
    columnsOf,
    columnsThatFit,
    onePlace,
    orderOf,
    pulledColumns,
    putAt,
    reordered,
    stacked,
  };

  // The card first: a grid asks its cards for what they are.
  customElements.define("lo9i-card", Card);
  customElements.define("lo9i-cards", Cards);
})();
