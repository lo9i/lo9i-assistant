// lo9i's Home cards for plugins' pages (docs/page-cards.md): the user moves a page's cards by dragging their header,
// sets their width by dragging their right edge, which snaps to the grid's columns, and folds one down to its header with
// the chevron beside its title, and lo9i keeps the layout. A page marks its cards, each with a header, and includes this:
//
//   <div id="parts" data-cards="trip">
//     <section data-card="map" data-columns="full"><header><h2>Map</h2></header>…</section>…
//   </div>
//   <script src="/_lo9i/cards.js"></script>
//
// The layout is the web app's Home's (clients/web/src/lib/home.ts, routes/home, lib/ui/home/SectionCard.svelte), its sums
// copied here since a page can't load the app's code: pageCards.test.ts fails when they stop agreeing. The page's scripts
// can't call the daemon (daemon/pages.py), so they ask the web app around the page to load and save it.
(() => {
  // The pages are served on the web app's port plus this (daemon/origins.py).
  const PAGES_PORT_OFFSET = 1;
  const LOAD = "lo9i:cards:load";
  const SAVE = "lo9i:cards:save";
  const RESET = "lo9i:cards:reset";
  // Home's: its widest card, the space between cards and a column's least width.
  const MAX_COLUMNS = 4;
  const GAP = 16;
  const COLUMN = 320;
  // How far a card's edge is pulled for it to take one more column, or one less.
  const PULL = 12;
  // What the daemon takes (core/mcp/page_cards.py).
  const NAME = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
  const MAX_CARDS = 100;
  // How long the cards wait, unseen, for the saved layout, so they don't jump to it.
  const LOAD_WAIT_MS = 800;
  // Where the pointer holds a dragged card, from its corner.
  const HOLD = 16;

  const TEXTS = {
    en: {
      up: "Move up",
      down: "Move down",
      drag: "Drag to move it",
      collapse: (title) => `Collapse ${title}`,
      expand: (title) => `Expand ${title}`,
      width: (title) => `Width of ${title}, in columns`,
      resize: "Drag to make it wider or narrower",
      wider: "Drag to make it wider",
      narrower: "Drag to make it narrower",
      reset: "Use the original layout",
    },
    es: {
      up: "Subir",
      down: "Bajar",
      drag: "Arrastra para moverla",
      collapse: (title) => `Contraer ${title}`,
      expand: (title) => `Expandir ${title}`,
      width: (title) => `Ancho de ${title}, en columnas`,
      resize: "Arrastra para hacerla más ancha o más angosta",
      wider: "Arrastra para hacerla más ancha",
      narrower: "Arrastra para hacerla más angosta",
      reset: "Usar la disposición original",
    },
  };
  const text = () => TEXTS[document.documentElement.lang.slice(0, 2)] ?? TEXTS.en;

  // Lucide's (lucide.dev, ISC), as the app's.
  const ICONS = {
    grip: '<circle cx="9" cy="12" r="1"/><circle cx="9" cy="5" r="1"/><circle cx="9" cy="19" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="15" cy="5" r="1"/><circle cx="15" cy="19" r="1"/>',
    up: '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>',
    down: '<path d="M12 5v14"/><path d="m19 12-7 7-7-7"/>',
    chevron: '<path d="m6 9 6 6 6-6"/>',
    reset: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
  };
  const icon = (name, size) =>
    `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>`;

  // Home's look (SectionCard.svelte, its page's grid), in the colors the extras' pages name as the app does.
  const STYLE = `
[data-lo9i-cards] { position: relative; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(${COLUMN}px, 100%), 1fr)); grid-auto-rows: 1px; gap: 0 ${GAP}px; align-items: start; reading-flow: grid-order; }
[data-lo9i-cards="waiting"] { visibility: hidden; }
[data-lo9i-cards] > [data-card] { position: relative; min-width: 0; margin: 0; }
[data-lo9i-cards] > [data-card] > header { cursor: grab; }
[data-lo9i-cards] > [data-card] > header:active { cursor: grabbing; }
.lo9i-card-grip { display: inline-flex; margin-right: 8px; vertical-align: -2px; color: var(--color-text-faint, #84878f); }
button.lo9i-card-toggle { display: inline-flex; flex: none; align-items: center; justify-content: center; width: 22px; height: 22px; margin: -3px 4px -3px -4px; padding: 0; border: 1px solid transparent; border-radius: 8px; background: transparent; color: var(--color-text-faint, #84878f); vertical-align: middle; cursor: pointer; }
button.lo9i-card-toggle:hover:not(:disabled) { background: var(--color-bg-card-hover, transparent); border-color: var(--color-border, currentColor); color: var(--color-text-primary, inherit); }
.lo9i-card-toggle svg { transition: transform 0.12s ease; }
.lo9i-card-toggle[aria-expanded="false"] svg { transform: rotate(-90deg); }
.lo9i-card-tools { display: flex; flex: none; gap: 2px; margin: 0; }
.lo9i-card-tools button { display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; margin: 0; padding: 0; border: 1px solid transparent; border-radius: 8px; background: transparent; color: var(--color-text-muted, #b6b9c0); cursor: pointer; }
.lo9i-card-tools button:hover:not(:disabled) { background: var(--color-bg-card-hover, transparent); border-color: var(--color-border, currentColor); color: var(--color-text-primary, inherit); }
.lo9i-card-tools button:disabled { opacity: 0.5; cursor: default; }
@media (hover: hover) {
  .lo9i-card-tools { opacity: 0; transition: opacity 0.12s ease; }
  [data-card]:hover > header > .lo9i-card-tools, [data-card]:focus-within > header > .lo9i-card-tools { opacity: 1; }
}
.lo9i-card-resize { position: absolute; z-index: 2; top: 16px; bottom: 16px; right: 0; width: 10px; margin: 0; cursor: ew-resize; touch-action: none; outline: none; }
.lo9i-card-resize.wider { cursor: e-resize; }
.lo9i-card-resize.narrower { cursor: w-resize; }
html.lo9i-card-resizing, html.lo9i-card-resizing * { cursor: ew-resize !important; user-select: none; }
.lo9i-card-resize::after { content: ""; position: absolute; top: 50%; right: 3px; width: 4px; height: 32px; transform: translateY(-50%); border-radius: 2px; background: var(--color-border, #84878f); opacity: 0; transition: opacity 0.12s ease; }
[data-card]:hover > .lo9i-card-resize::after, .lo9i-card-resize:focus-visible::after, .lo9i-card-resize.dragging::after { opacity: 1; }
.lo9i-card-resize.dragging::after, .lo9i-card-resize:focus-visible::after { background: var(--color-accent, #30d158); }
.lo9i-card-mark { position: absolute; z-index: 3; height: 3px; margin: 0; border-radius: 2px; background: color-mix(in srgb, var(--glow, rgb(100, 155, 160)) 90%, transparent); pointer-events: none; }
.lo9i-cards-foot { margin: 0; }
.lo9i-cards-foot button { display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border: 1px solid transparent; border-radius: 8px; background: transparent; color: var(--color-text-muted, #b6b9c0); font: inherit; font-size: 0.75rem; font-weight: 600; cursor: pointer; }
.lo9i-cards-foot button:hover { background: var(--color-bg-card-hover, transparent); color: var(--color-text-primary, inherit); }
`;

  // --- Home's sums (clients/web/src/lib/home.ts, which says what each is) ---

  function pulledColumns(from, pulled, column, gap, available) {
    const past = Math.abs(pulled) - PULL;
    const by = past < 0 ? 0 : 1 + Math.floor(past / (column + gap));
    return Math.max(1, Math.min(from + Math.sign(pulled) * by, available, MAX_COLUMNS));
  }

  function columnsThatFit(width, gap) {
    return Math.max(1, Math.floor((width + gap) / (COLUMN + gap)));
  }

  function masonry(spans, heights, available, gap) {
    const columns = Math.max(1, available);
    const ends = Array(columns).fill(0);
    return spans.map((asked, i) => {
      const span = Math.max(1, Math.min(asked, columns));
      const column = highest(ends, span);
      const top = Math.max(...ends.slice(column, column + span));
      const rows = Math.max(1, Math.ceil(heights[i] ?? 0));
      ends.fill(top + rows + gap, column, column + span);
      return { column: column + 1, span, row: top + 1, rows };
    });
  }

  function highest(ends, span) {
    let best = 0;
    let bestTop = Infinity;
    for (let column = 0; column + span <= ends.length; column++) {
      const top = Math.max(...ends.slice(column, column + span));
      if (top < bestTop) [best, bestTop] = [column, top];
    }
    return best;
  }

  function droppedAt(ids, spans, heights, available, gap, dragged, at) {
    const from = ids.indexOf(dragged);
    const others = ids.map((_, i) => i).filter((i) => i !== from);
    const column = Math.max(1, Math.min(at.column, available - Math.min(spans[from] ?? 1, available) + 1));
    const tries = [from, ...others.map((_, k) => k).filter((k) => k !== from), others.length];
    const ordered = (k) => [...others.slice(0, k), from, ...others.slice(k)];
    let best = { k: from, placed: [], score: Infinity };
    for (const k of tries) {
      const order = ordered(k);
      const placed = masonry(
        order.map((i) => spans[i]),
        order.map((i) => heights[i] ?? 0),
        available,
        gap,
      );
      const score = Math.abs(placed[k].column - column) * 1e6 + Math.abs(placed[k].row - at.row);
      if (score < best.score) best = { k, placed, score };
    }
    const named = ordered(best.k).map((i) => ids[i]);
    return { before: ids[others[best.k]] ?? null, mark: neighbour(named, best.placed, best.k) };
  }

  function neighbour(ids, placed, k) {
    const card = placed[k];
    const beside = placed
      .map((p, j) => ({ p, id: ids[j] }))
      .filter(({ p }, j) => j !== k && p.column < card.column + card.span && card.column < p.column + p.span);
    const above = beside.filter(({ p }) => p.row < card.row).sort((a, b) => b.p.row - a.p.row)[0];
    if (above) return { id: above.id, after: true };
    const below = beside.filter(({ p }) => p.row > card.row).sort((a, b) => a.p.row - b.p.row)[0];
    return below ? { id: below.id, after: false } : null;
  }

  // --- The order, widths and folds a page's cards have ---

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

  /** The columns a card asks for: what the user gave it, else the page's `data-columns`: a number, "full" for the whole
   * width or "half" for half the columns there are; one without it. */
  function columnsOf(columns, asked, available) {
    if (columns) return columns;
    if (asked === "full") return available;
    if (asked === "half") return Math.max(1, Math.floor(available / 2));
    return Math.max(1, Number.parseInt(asked, 10) || 1);
  }

  function webAppOrigin() {
    const port = Number(location.port || (location.protocol === "https:" ? 443 : 80)) - PAGES_PORT_OFFSET;
    return `${location.protocol}//${location.host.replace(/:\d+$/, "")}:${port}`;
  }

  function addStyle(css) {
    const style = document.createElement("style");
    style.textContent = css;
    document.head.append(style);
    return style;
  }
  let shared = null;
  // Every grid the page laid out: those with the same key share the layout.
  const made = [];

  class Cards {
    constructor(grid, key) {
      this.where = grid;
      this.number = made.push(this);
      this.key = key;
      this.origin = webAppOrigin();
      this.grid = null;
      this.cards = new Map();
      this.dressed = new WeakSet();
      // The user's layout, [{id, columns, collapsed}]; null for the page's own.
      this.saved = null;
      this.touched = false;
      this.waiting = window.parent !== window;
      this.resizing = null;
      this.dragged = null;
      shared ??= addStyle(STYLE);
      // Where each card goes, as rules rather than on the cards: htmx puts back a swapped element's own style.
      this.places = addStyle("");
      this.sizes = new ResizeObserver(() => this.layOut());
      this.mark = Object.assign(document.createElement("div"), { className: "lo9i-card-mark" });
      addEventListener("message", (event) => this.heard(event));
      addEventListener("dragend", () => this.dragEnd());
      // The page may draw a card again while its edge is dragged, so the page follows the pointer, not the edge.
      addEventListener("pointermove", (e) => this.resizeTo(e));
      addEventListener("pointerup", (e) => this.resizeEnd(e, true));
      addEventListener("pointercancel", (e) => this.resizeEnd(e, false));
      this.find();
      // The page may draw its cards, or all of the grid, again.
      const root = typeof grid === "string" ? document.body : grid;
      new MutationObserver(() => this.find()).observe(root, { childList: true, subtree: true });
      this.tell({ type: LOAD, key });
      if (this.waiting) setTimeout(() => this.show(), LOAD_WAIT_MS);
    }

    tell(message) {
      if (window.parent !== window) window.parent.postMessage(message, this.origin);
    }

    heard(event) {
      if (event.source !== window.parent || event.origin !== this.origin || event.data?.key !== this.key) return;
      const { type, cards } = event.data;
      if (type === RESET) this.saved = null;
      // One that comes after the user already moved something is out of date.
      else if (type === LOAD && !this.touched) this.saved = Array.isArray(cards) ? cards : null;
      else return;
      this.layOut();
      this.show();
    }

    show() {
      this.waiting = false;
      this.grid?.setAttribute("data-lo9i-cards", this.key);
    }

    /** The grid and its cards as they are on the page now. */
    find() {
      const grid = typeof this.where === "string" ? document.querySelector(this.where) : this.where;
      const found = [...(grid?.children ?? [])].filter((el) => NAME.test(el.dataset.card ?? ""));
      const same =
        grid === this.grid &&
        found.length === this.cards.size &&
        found.every((el) => this.cards.get(el.dataset.card) === el);
      if (same) return this.foot();
      if (grid && grid !== this.grid) this.take(grid);
      this.grid = grid;
      this.cards = new Map(found.map((el) => [el.dataset.card, el]));
      this.sizes.disconnect();
      if (!grid) return;
      this.sizes.observe(grid);
      for (const [id, card] of this.cards) {
        this.dress(id, card);
        this.sizes.observe(card);
      }
      this.layOut();
    }

    take(grid) {
      grid.setAttribute("data-lo9i-cards", this.waiting ? "waiting" : this.key);
      grid.setAttribute("data-lo9i-grid", this.number);
      grid.addEventListener("dragover", (e) => this.dragOver(e));
      grid.addEventListener("drop", (e) => this.drop(e));
    }

    /** What the user moves, resizes and folds a card with, as Home's. */
    dress(id, card) {
      if (this.dressed.has(card)) return;
      this.dressed.add(card);
      // Going back, htmx draws the page from its HTML as it was, with these but not what they do.
      const drawn =
        ":scope > .lo9i-card-resize, :scope > header > .lo9i-card-tools, :scope > header :is(.lo9i-card-grip, .lo9i-card-toggle)";
      for (const old of card.querySelectorAll(drawn)) old.remove();
      const header = card.querySelector(":scope > header");
      const heading = header?.querySelector("h1, h2, h3, h4");
      const title = (heading ?? card).textContent.trim().replace(/\s+/g, " ").slice(0, 80);
      if (header) {
        header.draggable = true;
        header.addEventListener("dragstart", (e) => e.target === header && this.dragStart(e, id, card));
        const grip = Object.assign(document.createElement("span"), {
          className: "lo9i-card-grip",
          innerHTML: icon("grip", 14),
        });
        grip.title = text().drag;
        grip.setAttribute("aria-hidden", "true");
        (heading ?? header).prepend(grip, this.toggle(id, title));
        const tools = Object.assign(document.createElement("span"), { className: "lo9i-card-tools" });
        tools.append(
          this.tool("up", () => this.moveBy(id, -1)),
          this.tool("down", () => this.moveBy(id, 1)),
        );
        header.firstElementChild.after(tools);
      }
      card.append(this.edge(id, card, title));
    }

    /** The chevron beside the title. `showToggle` says what it does now. */
    toggle(id, title) {
      const button = Object.assign(document.createElement("button"), {
        type: "button",
        className: "lo9i-card-toggle",
        innerHTML: icon("chevron", 16),
        draggable: true,
        onclick: () => this.keep(this.order(), { [id]: { collapsed: !this.given(id)?.collapsed } }),
      });
      button.dataset.title = title;
      // Pressed with the mouse moving a little, it would drag the card by its header.
      button.addEventListener("dragstart", (e) => {
        e.preventDefault();
        e.stopPropagation();
      });
      return button;
    }

    tool(name, onclick) {
      const button = Object.assign(document.createElement("button"), {
        type: "button",
        innerHTML: icon(name, 16),
        title: text()[name],
        onclick,
      });
      button.setAttribute("aria-label", text()[name]);
      return button;
    }

    // A focusable separator is a widget (ARIA's window splitter): dragged, or resized with its arrow keys.
    edge(id, card, title) {
      const edge = Object.assign(document.createElement("div"), {
        className: "lo9i-card-resize",
        tabIndex: 0,
      });
      const says = {
        role: "separator",
        "aria-orientation": "vertical",
        "aria-label": text().width(title),
        "aria-valuemin": 1,
        "aria-valuemax": MAX_COLUMNS,
      };
      for (const [name, value] of Object.entries(says)) edge.setAttribute(name, value);
      edge.addEventListener("pointerdown", (e) => this.resizeStart(e, id));
      edge.addEventListener("keydown", (e) => this.resizeBy(e, id));
      return edge;
    }

    // --- Where each card is ---

    page() {
      const tracks = getComputedStyle(this.grid).gridTemplateColumns.split(" ");
      const available = columnsThatFit(this.grid.clientWidth, GAP);
      return { column: Number.parseFloat(tracks[0]) || this.grid.clientWidth, available };
    }

    order() {
      return orderOf([...this.cards.keys()], this.saved);
    }

    /** What the user gave a card: its width, whether it's folded. */
    given(id) {
      return this.saved?.find((card) => card.id === id);
    }

    /** The cards on the page in their order, with the columns each asks for and its height. */
    laid() {
      const { available } = this.page();
      const widths = new Map((this.saved ?? []).map((card) => [card.id, card.columns]));
      const ids = this.order().filter((id) => this.cards.has(id));
      return {
        available,
        ids,
        spans: ids.map((id) => columnsOf(widths.get(id), this.cards.get(id).dataset.columns, available)),
        heights: ids.map((id) => this.cards.get(id).offsetHeight),
      };
    }

    layOut() {
      if (!this.grid?.isConnected) return;
      const { available, ids, spans, heights } = this.laid();
      const rules = masonry(spans, heights, available, GAP).map((place, i) => {
        const card = this.cards.get(ids[i]);
        const at = this.resizing?.id === ids[i] ? this.resizing : null;
        const span = at?.to ?? place.span;
        // One dragged wider moves left rather than past the page's columns.
        const column = at ? Math.max(1, Math.min(place.column, at.available - span + 1)) : place.column;
        const [up, down] = card.querySelectorAll(":scope > header > .lo9i-card-tools > button");
        if (up) [up.disabled, down.disabled] = [i === 0, i === ids.length - 1];
        this.showEdge(card.querySelector(":scope > .lo9i-card-resize"), span, available, at !== null);
        const fold = this.showToggle(ids[i], card);
        return `${fold}[data-lo9i-grid="${this.number}"] > [data-card="${ids[i]}"] { order: ${i}; grid-column: ${column} / span ${span}; grid-row: ${place.row} / span ${place.rows};${at ? " z-index: 2;" : ""} }`;
      });
      // On one column there's nothing to resize.
      if (available < 2)
        rules.push(`[data-lo9i-grid="${this.number}"] > [data-card] > .lo9i-card-resize { display: none; }`);
      const css = rules.join("\n");
      if (this.places.textContent !== css) this.places.textContent = css;
      this.foot();
    }

    /** A card's edge as wide as it is now: which ways it can go. */
    showEdge(edge, span, available, dragging) {
      const way = span === 1 ? "wider" : span >= Math.min(available, MAX_COLUMNS) ? "narrower" : "resize";
      edge.setAttribute("aria-valuenow", span);
      edge.title = text()[way];
      edge.classList.toggle("wider", way === "wider");
      edge.classList.toggle("narrower", way === "narrower");
      edge.classList.toggle("dragging", dragging);
    }

    /** A card's chevron as the card is now, and the rules that fold it down to its header, "" for a whole one. The page's
     * own spacing under the header goes too, so it's as tall as its header and the space the card has above it. */
    showToggle(id, card) {
      const toggle = card.querySelector(":scope > header .lo9i-card-toggle");
      // Without its chevron there's no way to unfold it.
      if (!toggle) return "";
      const collapsed = this.given(id)?.collapsed === true;
      const label = text()[collapsed ? "expand" : "collapse"](toggle.dataset.title);
      toggle.title = label;
      toggle.setAttribute("aria-label", label);
      toggle.setAttribute("aria-expanded", String(!collapsed));
      if (!collapsed) return "";
      const at = `[data-lo9i-grid="${this.number}"] > [data-card="${id}"]`;
      return `${at} { min-height: 0 !important; padding-bottom: ${getComputedStyle(card).paddingTop || 0} !important; }
${at} > :not(header, .lo9i-card-resize) { display: none !important; }
${at} > header { margin-bottom: 0 !important; border-bottom-color: transparent !important; }
${at} > .lo9i-card-resize { top: 0; bottom: 0; }
${at} > .lo9i-card-resize::after { height: 20px; }
`;
    }

    /** The page's other grids with this layout. */
    alike() {
      return made.filter((other) => other !== this && other.key === this.key);
    }

    /** Under the grid (the last of those with this layout) while the user has one of their own: the way back to the
     * page's. */
    foot() {
      const foot = this.grid?.parentElement?.querySelector(":scope > .lo9i-cards-foot");
      const follows = ({ grid }) =>
        grid?.isConnected && this.grid.compareDocumentPosition(grid) & Node.DOCUMENT_POSITION_FOLLOWING;
      if (!this.grid || !this.saved || this.alike().some(follows)) return void foot?.remove();
      if (foot && foot === this.footer) return;
      foot?.remove();
      const footer = Object.assign(document.createElement("div"), { className: "lo9i-cards-foot" });
      const button = Object.assign(document.createElement("button"), { type: "button", innerHTML: icon("reset", 14) });
      button.append(text().reset);
      // The app asks first, in its own dialog, and answers with the same once it's done.
      button.onclick = () => this.tell({ type: RESET, key: this.key });
      footer.append(button);
      this.footer = footer;
      this.grid.after(footer);
    }

    // --- What the user changes ---

    /** Saves the cards in `order`, with what `changes` gives some of them (`columns`, `collapsed`). */
    keep(order, changes = {}) {
      const cards = order.map((id) => ({ id, columns: 0, collapsed: false, ...this.given(id), ...changes[id] }));
      this.saved =
        cards.length > MAX_CARDS ? cards.filter((card) => this.cards.has(card.id)).slice(0, MAX_CARDS) : cards;
      this.touched = true;
      this.layOut();
      for (const other of this.alike()) {
        other.saved = this.saved;
        other.touched = true;
        other.layOut();
      }
      this.tell({ type: SAVE, key: this.key, cards: this.saved });
    }

    moveBy(id, by) {
      const { ids } = this.laid();
      const from = ids.indexOf(id);
      const to = from + by;
      if (from < 0 || to < 0 || to >= ids.length) return;
      [ids[from], ids[to]] = [ids[to], ids[from]];
      this.keep(reordered(this.order(), ids));
    }

    resize(id, to) {
      const { available, ids, spans } = this.laid();
      if (to >= 1 && to <= Math.min(available, MAX_COLUMNS) && to !== Math.min(spans[ids.indexOf(id)], available))
        this.keep(this.order(), { [id]: { columns: to } });
    }

    resizeBy(e, id) {
      const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!by) return;
      e.preventDefault();
      const { available, ids, spans } = this.laid();
      this.resize(id, Math.min(spans[ids.indexOf(id)], available) + by);
    }

    resizeStart(e, id) {
      if (e.button !== 0) return;
      e.preventDefault();
      // Outside the page's frame too; the root stays when the page draws its cards again.
      const root = document.documentElement;
      root.setPointerCapture(e.pointerId);
      root.classList.add("lo9i-card-resizing");
      const { available, ids, spans } = this.laid();
      const from = Math.min(spans[ids.indexOf(id)], available);
      this.resizing = { id, pointer: e.pointerId, x: e.clientX, from, available, to: from };
      this.layOut();
    }

    resizeTo(e) {
      const at = this.resizing;
      if (at?.pointer !== e.pointerId) return;
      const { column, available } = this.page();
      const to = pulledColumns(at.from, e.clientX - at.x, column, GAP, available);
      if (to === at.to) return;
      at.to = to;
      this.layOut();
    }

    resizeEnd(e, done) {
      const was = this.resizing;
      if (was?.pointer !== e.pointerId) return;
      document.documentElement.classList.remove("lo9i-card-resizing");
      this.resizing = null;
      if (done && this.cards.has(was.id)) this.resize(was.id, was.to);
      this.layOut();
    }

    dragStart(e, id, card) {
      this.dragged = id;
      // Some browsers drag only what carries data.
      e.dataTransfer.setData("application/x-lo9i-page-card", id);
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setDragImage(card, HOLD, HOLD);
    }

    dragEnd() {
      this.dragged = null;
      this.mark.remove();
    }

    /** Where the dragged card would go if dropped where the pointer is, anywhere on the grid. */
    dropAt(e) {
      const { available, ids, spans, heights } = this.laid();
      if (!ids.includes(this.dragged)) return null;
      const box = this.grid.getBoundingClientRect();
      return droppedAt(ids, spans, heights, available, GAP, this.dragged, {
        column: Math.floor(Math.max(0, e.clientX - HOLD - box.left) / (this.page().column + GAP)) + 1,
        row: Math.round(e.clientY - HOLD - box.top) + 1,
      });
    }

    dragOver(e) {
      if (this.dragged === null) return;
      e.preventDefault();
      const mark = this.dropAt(e)?.mark;
      if (!mark) return this.mark.remove();
      // A bar right above or under that card, in the gap between cards.
      const card = this.cards.get(mark.id);
      const top = mark.after ? card.offsetTop + card.offsetHeight + 7 : card.offsetTop - 10;
      Object.assign(this.mark.style, { left: `${card.offsetLeft}px`, width: `${card.offsetWidth}px`, top: `${top}px` });
      if (this.mark.parentElement !== this.grid) this.grid.append(this.mark);
    }

    drop(e) {
      const id = this.dragged;
      if (id === null) return;
      e.preventDefault();
      const at = this.dropAt(e);
      this.dragEnd();
      if (!at || at.before === id) return;
      const { ids } = this.laid();
      const next = ids.filter((other) => other !== id);
      next.splice(at.before === null ? next.length : next.indexOf(at.before), 0, id);
      if (next.some((other, i) => other !== ids[i])) this.keep(reordered(this.order(), next));
    }
  }

  /** Lays the cards of `grid` out as lo9i's Home, moved, resized and folded by the user, and keeps the layout in lo9i. `grid`: the
   * element, or a selector for one the page draws again; its cards are its children with `data-card`, an id that stays the
   * same. `key`: which of the page's layouts it is; grids with the same one share it. */
  function cards({ grid, key }) {
    if (!NAME.test(key)) throw new Error(`lo9i cards: ${key} isn't a key`);
    new Cards(grid, key);
  }
  // What the web app's tests compare with Home's.
  cards.sums = { MAX_COLUMNS, columnsOf, columnsThatFit, droppedAt, masonry, orderOf, pulledColumns, reordered };

  window.lo9i = Object.assign(window.lo9i || {}, { cards });

  // The grids that name their layout (data-cards), each once, by its id: the page may draw it again.
  const marked = new Set();
  function layMarked() {
    for (const { id, dataset } of document.querySelectorAll("[data-cards][id]")) {
      if (marked.has(id)) continue;
      marked.add(id);
      cards({ grid: `[id="${id}"]`, key: dataset.cards });
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", layMarked);
  else layMarked();
  // What htmx draws may bring more (another month's).
  document.addEventListener("htmx:load", layMarked);
})();
