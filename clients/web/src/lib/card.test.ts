// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CardLayout } from "./card";

vi.stubGlobal(
  "ResizeObserver",
  class {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  },
);
await import("./card");

type Placed = { column: number; span: number; row: number; rows: number };
type Put = { order: number[]; columns: number[]; mark: { column: number; span: number; row: number } };
type Sums = {
  columnsThatFit: (width: number, gap: number) => number;
  pulledColumns: (from: number, pulled: number, column: number, gap: number, available: number) => number;
  columnsIn: (spans: number[], wholes: number[], available: number, gap: number, kept?: number[]) => number[];
  stacked: (columns: number[], spans: number[], heights: number[], available: number, gap: number) => Placed[];
  putAt: (placed: Placed[], from: number, at: { column: number; row: number; span?: number }, available: number, gap: number) => Put | null;
  onePlace: (placed: Placed[], from: number, by: number, available: number) => { column: number; row: number } | null;
  columnsOf: (columns: number | undefined, asked: string | undefined, available: number) => number;
  orderOf: (shown: string[], saved: { id: string }[] | null) => string[];
  reordered: (order: string[], shown: string[]) => string[];
};
type Card = HTMLElement & { placed: Placed & { at: number; dragging: boolean } };
type Grid = HTMLElement & { layout: CardLayout[] | null | undefined };

const { columnsIn, columnsOf, columnsThatFit, onePlace, orderOf, pulledColumns, putAt, reordered, stacked } = (
  customElements.get("lo9i-cards") as unknown as { sums: Sums }
).sums;
const masonry = (spans: number[], wholes: number[], available: number, gap: number, heights = wholes): Placed[] =>
  stacked(columnsIn(spans, wholes, available, gap), spans, heights, available, gap);

describe("where a card goes", () => {
  it("has the columns the page has room for, 320px each and 16px apart", () => {
    expect([0, 300, 655, 656, 991, 992, 1328, 1460].map((width) => columnsThatFit(width, 16))).toEqual([1, 1, 1, 2, 2, 3, 4, 4]);
  });

  it("takes a column more or less as its edge is pulled, then one per column", () => {
    expect([0, 11, 12, 347, 348].map((pulled) => pulledColumns(1, pulled, 320, 16, 4))).toEqual([1, 1, 2, 2, 3]);
    expect([-11, -12, -348].map((pulled) => pulledColumns(3, pulled, 320, 16, 4))).toEqual([3, 2, 1]);
    expect(pulledColumns(2, 900, 320, 16, 2)).toBe(2);
    expect(pulledColumns(1, -900, 320, 16, 4)).toBe(1);
  });

  it("sits right under the card above it in its columns, not below its row's tallest card", () => {
    // Two columns, 16px apart: a is tall, b short; c goes under b, d under c while that still ends above a.
    expect(masonry([1, 1, 1, 1], [300, 100, 80, 50], 2, 16)).toEqual([
      { column: 1, span: 1, row: 1, rows: 300 },
      { column: 2, span: 1, row: 1, rows: 100 },
      { column: 2, span: 1, row: 117, rows: 80 },
      { column: 2, span: 1, row: 213, rows: 50 },
    ]);
  });

  it("keeps a wide card's columns, under the lowest of them, and never wider than the page", () => {
    expect(masonry([2, 1, 1], [200, 100, 40], 3, 10)).toEqual([
      { column: 1, span: 2, row: 1, rows: 200 },
      { column: 3, span: 1, row: 1, rows: 100 },
      { column: 3, span: 1, row: 111, rows: 40 },
    ]);
    expect(masonry([1, 2], [100, 50], 3, 10)[1]).toEqual({ column: 2, span: 2, row: 1, rows: 50 });
    expect(masonry([4, 1], [10.2, 0], 1, 16)).toEqual([
      { column: 1, span: 1, row: 1, rows: 11 },
      { column: 1, span: 1, row: 28, rows: 1 },
    ]);
    expect(masonry([], [], 3, 16)).toEqual([]);
  });

  it("keeps every card's column when one is collapsed, and moves up only what's under it", () => {
    const [spans, wholes] = [
      [1, 1, 1, 1],
      [300, 100, 80, 200],
    ];
    const places = (heights: number[]) => masonry(spans, wholes, 2, 16, heights).map(({ column, row }) => [column, row]);
    expect(places(wholes)).toEqual([
      [1, 1],
      [2, 1],
      [2, 117],
      [2, 213],
    ]);
    // The first collapsed: by the heights there are now, the third would go under it.
    expect(places([50, 100, 80, 200])).toEqual(places(wholes));
    expect(places([300, 50, 80, 200])).toEqual([
      [1, 1],
      [2, 1],
      [2, 67],
      [2, 163],
    ]);
  });
});

describe("a card put somewhere", () => {
  // Three columns 16px apart, as the user had them: a, b and c short in the first; d tall in the second with e under it; f in
  // the third; and w, two columns wide, under c and e.
  const ids = ["a", "b", "c", "d", "e", "f", "w"];
  const placed = stacked([0, 0, 0, 1, 1, 2, 0], [1, 1, 1, 1, 1, 1, 2], [50, 100, 50, 300, 50, 500, 200], 3, 16);
  /** Each column's cards, down it, once `id` is dropped there, and the mark. */
  const drop = (id: string, column: number, row: number) => {
    const put = putAt(placed, ids.indexOf(id), { column, row }, 3, 16);
    if (!put) return null;
    const down = [0, 1, 2].map((c) => put.order.filter((i) => put.columns[i] === c).map((i) => ids[i]));
    return { down: down.map((names) => names.join("")), mark: put.mark };
  };

  it("goes at the end of a column from the empty space under it, and no other card changes places", () => {
    expect(placed.map(({ row }) => row)).toEqual([1, 67, 183, 1, 317, 1, 383]);
    // Under c, over the wide one: what was reported to swap c and e.
    expect(drop("e", 1, 300)).toEqual({ down: ["abcew", "d", "f"], mark: { column: 1, span: 1, row: 249 } });
    expect(drop("a", 3, 5000)).toEqual({ down: ["bcw", "de", "fa"], mark: { column: 3, span: 1, row: 517 } });
    expect(drop("f", 1, 5000)?.down).toEqual(["abcwf", "de", ""]);
  });

  it("goes over a card from its upper half and under it from its lower one, in its own column too", () => {
    expect(drop("f", 1, 110)).toEqual({ down: ["afbcw", "de", ""], mark: { column: 1, span: 1, row: 67 } });
    expect(drop("f", 1, 120)).toEqual({ down: ["abfcw", "de", ""], mark: { column: 1, span: 1, row: 183 } });
    expect(drop("f", 1, 1)).toEqual({ down: ["fabcw", "de", ""], mark: { column: 1, span: 1, row: 1 } });
    expect(drop("a", 1, 120)?.down).toEqual(["bacw", "de", "f"]);
  });

  it("stays when it's put where it is", () => {
    expect([drop("b", 1, 70), drop("b", 1, 160), drop("a", 1, 80), drop("w", 1, 400), drop("f", 3, 5000)]).toEqual(Array(5).fill(null));
  });

  it("fits a wide card in the page, under what's above it in all its columns", () => {
    expect(drop("w", 3, 5000)).toEqual({ down: ["abc", "dew", "f"], mark: { column: 2, span: 2, row: 517 } });
  });

  it("takes the columns before it, or leaves them, moving only what's in the way", () => {
    // The tall d of the second column, from the first: a stays above it; b and c go under it, then the wide one.
    const wider = putAt(placed, 3, { column: 1, row: 1, span: 2 }, 3, 16);
    expect(wider?.columns).toEqual([0, 0, 0, 0, 1, 2, 0]);
    const down = (put: Put | null, column: number) =>
      put?.order
        .filter((i) => put.columns[i] === column)
        .map((i) => ids[i])
        .join("");
    expect(down(wider, 0)).toBe("dabcw");
    // The wide one leaves the first column.
    const narrower = putAt(placed, 6, { column: 2, row: 383, span: 1 }, 3, 16);
    expect([down(narrower, 0), down(narrower, 1), down(narrower, 2)]).toEqual(["abc", "dew", "f"]);
    expect(putAt(placed, 6, { column: 1, row: 383, span: 2 }, 3, 16)).toBeNull();
  });

  it("can have a column no card is in", () => {
    const two = stacked([0, 0], [1, 1], [50, 50], 3, 16);
    expect(putAt(two, 0, { column: 3, row: 400 }, 3, 16)).toEqual({
      order: [1, 0],
      columns: [2, 0],
      mark: { column: 3, span: 1, row: 1 },
    });
  });

  it("goes one place up or down its column, then to the end of the one before or the top of the one after", () => {
    const step = (id: string, by: number) => {
      const at = onePlace(placed, ids.indexOf(id), by, 3);
      return at && drop(id, at.column, at.row)?.down;
    };
    expect(step("b", -1)).toEqual(["bacw", "de", "f"]);
    expect(step("b", 1)).toEqual(["acbw", "de", "f"]);
    expect(step("d", -1)).toEqual(["abcwd", "e", "f"]);
    // Under the wide one, which is in its column too.
    expect(putAt(placed, 4, onePlace(placed, 4, 1, 3)!, 3, 16)?.mark).toEqual({ column: 2, span: 1, row: 599 });
    expect([step("a", -1), step("f", 1)]).toEqual([null, null]);
  });

  it("keeps the column it was left in, or one that fits, and takes the shortest without one", () => {
    expect(columnsIn([1, 1, 2, 1], [10, 10, 10, 10], 3, 16, [1, 1, 3, 0])).toEqual([0, 0, 1, 1]);
  });
});

describe("a card's width and place", () => {
  it("gives a card the user's width, else the page's", () => {
    expect(columnsOf(3, "full", 4)).toBe(3);
    expect([1, 2, 3, 4].map((available) => columnsOf(0, "half", available))).toEqual([1, 1, 1, 2]);
    expect(columnsOf(0, "full", 3)).toBe(3);
    expect([1, 2, 3, 4].map((available) => columnsOf(0, "rest", available))).toEqual([1, 2, 2, 3]);
    expect(columnsOf(undefined, "2", 4)).toBe(2);
    expect(columnsOf(undefined, undefined, 4)).toBe(1);
  });

  it("puts a card never placed after the one before it, and keeps the place of one that's gone", () => {
    expect(orderOf(["a", "b", "c"], null)).toEqual(["a", "b", "c"]);
    expect(orderOf(["new", "a", "b"], [{ id: "b" }, { id: "gone" }, { id: "a" }])).toEqual(["new", "b", "gone", "a"]);
    expect(orderOf(["a", "new", "b"], [{ id: "b" }, { id: "a" }])).toEqual(["b", "a", "new"]);
    expect(reordered(["b", "gone", "a"], ["a", "b"])).toEqual(["a", "gone", "b"]);
  });
});

const html = (id: string) => `<lo9i-card name="${id}" heading="${id}"><p>Body</p></lo9i-card>`;
const grid = (key: string, ids = ["a", "b", "c"], id = "parts") =>
  `<lo9i-cards id="${id}" key="${key}">${ids.map(html).join("")}</lo9i-cards>`;
const at = (selector = "#parts") => document.querySelector(selector) as Grid;
const card = (id: string, inside = "#parts") => document.querySelector(`${inside} > [name="${id}"]`) as Card;
const part = (id: string, selector: string, inside?: string) => card(id, inside).shadowRoot?.querySelector(selector) as HTMLButtonElement;
const drawn = (inside = "#parts") =>
  ([...document.querySelectorAll(`${inside} > lo9i-card`)] as Card[])
    .sort((a, b) => a.placed.at - b.placed.at)
    .map((el) => el.getAttribute("name"));
const foot = (inside = "#parts") => at(inside).shadowRoot?.querySelector(".foot") as HTMLElement;
const pointer = (type: string, x: number) =>
  Object.assign(new MouseEvent(type, { clientX: x, button: 0, bubbles: true, cancelable: true, composed: true }), { pointerId: 1 });
// Each test's own layout, as a page's scripts keep one for as long as the page is open.
let key = "";
let tests = 0;

beforeEach(() => {
  key = `trip-${++tests}`;
});
afterEach(() => {
  document.body.innerHTML = "";
  document.documentElement.lang = "";
  vi.restoreAllMocks();
});

describe("<lo9i-cards>", () => {
  it("moves its cards with their arrows, and keeps them moved when the page draws them again", async () => {
    document.body.innerHTML = grid(key);
    expect(drawn()).toEqual(["a", "b", "c"]);
    expect(foot().hidden).toBe(true);
    expect([part("a", ".up").disabled, part("c", ".down").disabled]).toEqual([true, true]);
    part("c", ".up").click();
    expect(drawn()).toEqual(["a", "c", "b"]);
    expect(foot().hidden).toBe(false);
    expect(foot().textContent).toContain("original layout");
    document.body.innerHTML = grid(key);
    expect(drawn()).toEqual(["a", "c", "b"]);
    // One card of it alone, as htmx does.
    card("c").outerHTML = html("c");
    at().insertAdjacentHTML("beforeend", html("d"));
    await Promise.resolve();
    expect(drawn()).toEqual(["a", "c", "d", "b"]);
  });

  it("resizes a card by a short pull of its edge, also when the page draws it again meanwhile", () => {
    document.documentElement.setPointerCapture = vi.fn();
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(700);
    document.body.innerHTML = grid(key);
    const edge = () => part("a", ".resize");
    expect(edge().title).toBe("Drag to make it wider");
    edge().dispatchEvent(pointer("pointerdown", 300));
    expect(edge().classList.contains("dragging")).toBe(true);
    card("a").outerHTML = html("a");
    at().prepend(card("a"));
    window.dispatchEvent(pointer("pointermove", 320));
    window.dispatchEvent(pointer("pointerup", 320));
    expect(edge().getAttribute("aria-valuenow")).toBe("2");
    expect(edge().classList.contains("dragging")).toBe(false);
    expect(edge().title).toBe("Drag to make it narrower");
    edge().dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft" }));
    expect(edge().getAttribute("aria-valuenow")).toBe("1");
  });

  it("resizes a card by its left edge, its right one and the others' columns staying, and keeps it so", () => {
    document.documentElement.setPointerCapture = vi.fn();
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1000);
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(100);
    const ids = ["a", "b", "c", "d"];
    document.body.innerHTML = grid(key, ids);
    const places = () => ids.map((id) => [card(id).placed.column, card(id).placed.span, card(id).placed.row]);
    const edge = (id: string) => part(id, ".resize.left");
    const drag = (id: string, by: number) => {
      edge(id).dispatchEvent(pointer("pointerdown", 500));
      window.dispatchEvent(pointer("pointermove", 500 + by));
      const shown = [card(id).placed.column, card(id).placed.span];
      window.dispatchEvent(pointer("pointerup", 500 + by));
      return shown;
    };
    // In the first column and as narrow as it gets, it has no way to go.
    expect(ids.map((id) => edge(id).hidden)).toEqual([true, false, false, true]);
    expect(edge("c").title).toBe("Drag to make it wider");
    // One column, then all there are before it.
    expect(drag("c", -20)).toEqual([2, 2]);
    const wide = [
      [1, 1, 1],
      [2, 1, 117],
      [2, 2, 1],
      [1, 1, 117],
    ];
    expect(places()).toEqual(wide);
    document.body.innerHTML = grid(key, ids);
    expect(places()).toEqual(wide);
    expect(drag("c", -900)).toEqual([1, 3]);
    expect([edge("c").hidden, edge("c").title]).toEqual([false, "Drag to make it narrower"]);
    const arrow = (key: string) => edge("c").dispatchEvent(new KeyboardEvent("keydown", { key }));
    arrow("ArrowLeft");
    expect(places()[2].slice(0, 2)).toEqual([1, 3]);
    arrow("ArrowRight");
    arrow("ArrowRight");
    expect(places().map(([column, span]) => [column, span])).toEqual([
      [1, 1],
      [2, 1],
      [3, 1],
      [1, 1],
    ]);
  });

  it("asks the app around the page for its layout, says each change, and goes back when the app says so", () => {
    const post = vi.fn();
    const app = { postMessage: post } as unknown as Window;
    vi.spyOn(window, "parent", "get").mockReturnValue(app);
    const origin = `${location.protocol}//${location.hostname}:${Number(location.port || 80) - 1}`;
    const say = (data: object) => window.dispatchEvent(new MessageEvent("message", { data: { key, ...data }, origin, source: app }));
    document.body.innerHTML = grid(key, ["a", "b"]);
    expect(post).toHaveBeenLastCalledWith({ type: "lo9i:cards:load", key }, origin);
    expect(at().hasAttribute("waiting")).toBe(true);
    say({ type: "lo9i:cards:load", cards: [{ id: "a", columns: 2, collapsed: true }] });
    expect(at().hasAttribute("waiting")).toBe(false);
    const folded = () => ["a", "b"].map((id) => part(id, ".body").hidden);
    expect(folded()).toEqual([true, false]);
    expect(part("a", ".toggle").getAttribute("aria-expanded")).toBe("false");
    expect(part("a", ".toggle").title).toBe("Expand a");
    part("b", ".toggle").click();
    part("a", ".toggle").click();
    expect(folded()).toEqual([false, true]);
    const cards = [
      { id: "a", columns: 2, collapsed: false },
      { id: "b", columns: 0, collapsed: true },
    ];
    expect(post).toHaveBeenLastCalledWith({ type: "lo9i:cards:save", key, cards }, origin);
    document.body.innerHTML = grid(key, ["a", "b"]);
    expect(folded()).toEqual([false, true]);
    foot().querySelector("button")?.click();
    expect(post).toHaveBeenLastCalledWith({ type: "lo9i:cards:reset", key }, origin);
    expect(folded()).toEqual([false, true]);
    say({ type: "lo9i:cards:reset", cards: null });
    expect(folded()).toEqual([false, false]);
    expect(foot().hidden).toBe(true);
  });

  it("takes its layout from whoever has it, and gives them each change", () => {
    const post = vi.spyOn(window, "postMessage");
    document.body.innerHTML = `<lo9i-cards id="parts">${["a", "b"].map(html).join("")}</lo9i-cards>`;
    const said: CardLayout[][] = [];
    at().addEventListener("layoutchange", (e) => said.push((e as CustomEvent<CardLayout[]>).detail));
    const b = { id: "b", columns: 0, collapsed: true };
    const a = { id: "a", columns: 2, collapsed: false };
    at().layout = [b, a];
    expect(drawn()).toEqual(["b", "a"]);
    expect(card("b").hasAttribute("collapsed")).toBe(true);
    part("a", ".up").click();
    expect(said).toEqual([[a, b]]);
    // Back to the page's own: whoever has it asks, and gives none.
    const reset = vi.fn();
    at().addEventListener("layoutreset", reset);
    foot().querySelector("button")?.click();
    expect([reset.mock.calls.length, drawn()]).toEqual([1, ["a", "b"]]);
    at().layout = null;
    expect([foot().hidden, card("b").hasAttribute("collapsed")]).toEqual([true, false]);
    expect(post).not.toHaveBeenCalled();
  });

  it("keeps each card in its column once one was collapsed, also when what's in it is drawn taller, until one is moved", () => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(700);
    const wholes: Record<string, number> = { a: 300, b: 100, c: 80 };
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(function (this: HTMLElement) {
      return this.hasAttribute("collapsed") ? 50 : (wholes[this.getAttribute("name") ?? ""] ?? 0);
    });
    document.body.innerHTML = grid(key);
    const places = () => ["a", "b", "c"].map((id) => [card(id).placed.column, card(id).placed.row]);
    const open = places();
    expect(open).toEqual([
      [1, 1],
      [2, 1],
      [2, 117],
    ]);
    part("a", ".toggle").click();
    expect(places()).toEqual(open);
    part("b", ".toggle").click();
    expect(places()).toEqual([
      [1, 1],
      [2, 1],
      [2, 67],
    ]);
    // Drawn again after a reload with both collapsed, the same.
    document.body.innerHTML = grid(key);
    expect(places()[2]).toEqual([2, 67]);
    wholes.b = 900;
    part("b", ".toggle").click();
    expect(places()[2]).toEqual([2, 917]);
    // Over b, then the end of the column before.
    part("c", ".up").click();
    expect(places()).toEqual([
      [1, 1],
      [2, 97],
      [2, 1],
    ]);
    part("c", ".up").click();
    expect(places().map(([column]) => column)).toEqual([1, 2, 1]);
  });

  it("puts a card where it's dropped, shown by a bar, and keeps it there when the page is drawn again", () => {
    const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(700);
    const tall: Record<string, number> = { a: 300, b: 100, c: 80 };
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(function (this: HTMLElement) {
      return tall[this.getAttribute("name") ?? ""] ?? 0;
    });
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 700, 300));
    document.body.innerHTML = grid(key);
    const mark = () => at().shadowRoot?.querySelector(".mark") as HTMLElement;
    const drag = (type: string, el: EventTarget, x = 0, y = 0) => {
      const event = new MouseEvent(type, { clientX: x, clientY: y, bubbles: true, cancelable: true, composed: true });
      el.dispatchEvent(Object.assign(event, { dataTransfer: { setData: vi.fn(), setDragImage: vi.fn() } }));
      return event.defaultPrevented;
    };
    const columns = () => ["a", "b", "c"].map((id) => card(id).placed.column);
    expect(columns()).toEqual([1, 2, 2]);
    // Nothing of the grid's is dragged.
    expect(drag("dragover", at(), 10, 290)).toBe(false);
    drag("dragstart", part("b", "header"));
    expect(drag("dragover", document.body, 900, 290)).toBe(false);
    // Below the grid, the end of its first column.
    expect(drag("dragover", document.body, 10, 500)).toBe(true);
    expect([mark().hidden, mark().style.left, mark().style.top, mark().style.width]).toEqual([false, "0px", "306px", "342px"]);
    drag("drop", document.body, 10, 500);
    expect([mark().hidden, ...columns()]).toEqual([true, 1, 1, 2]);
    document.body.innerHTML = grid(key);
    expect(columns()).toEqual([1, 1, 2]);
    // Another page's columns: by their order. Back to these, where they were.
    width.mockReturnValue(1000);
    document.body.innerHTML = grid(key);
    expect(columns()).toEqual([1, 3, 2]);
    width.mockReturnValue(700);
    document.body.innerHTML = grid(key);
    expect(columns()).toEqual([1, 1, 2]);
  });

  it("lays out alike every grid with the same key, with one way back", () => {
    document.body.innerHTML = `<div>${grid(key)}</div><div>${grid(key, ["b", "c", "d"], "next")}</div>`;
    part("c", ".up", "#next").click();
    expect(drawn()).toEqual(["a", "c", "b"]);
    part("b", ".up").click();
    expect(drawn()).toEqual(["a", "b", "c"]);
    expect([foot().hidden, foot("#next").hidden]).toEqual([true, false]);
    at("#next").remove();
    expect(foot().hidden).toBe(false);
  });
});

describe("<lo9i-card>", () => {
  it("is said to be a mistake outside a grid, and so is a grid that keeps no layout", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    document.body.innerHTML = `<lo9i-card heading="Alone">Body</lo9i-card>`;
    expect(error).toHaveBeenCalledOnce();
    document.body.innerHTML = `<lo9i-cards>${html("a")}</lo9i-cards>`;
    expect(error).toHaveBeenCalledTimes(2);
    document.body.innerHTML = grid(key);
    expect(error).toHaveBeenCalledTimes(2);
  });

  it("is dragged by its title bar, but not by a button in it", () => {
    document.body.innerHTML = grid(key);
    card("a").insertAdjacentHTML("beforeend", `<button slot="actions"><i>Edit</i></button>`);
    const header = part("a", "header");
    const press = (el: Element | null) => el?.dispatchEvent(pointer("pointerdown", 0));
    press(part("a", "h2"));
    expect(header.draggable).toBe(true);
    press(part("a", ".toggle"));
    expect(header.draggable).toBe(false);
    press(part("a", ".grip"));
    expect(header.draggable).toBe(true);
    press(card("a").querySelector("i"));
    expect(header.draggable).toBe(false);
  });

  it("shows full screen whole until Esc, which a dialog over it takes first", () => {
    document.body.innerHTML = grid(key);
    expect(part("a", ".full").hidden).toBe(true);
    card("a").setAttribute("full-screen", "");
    part("a", ".toggle").click();
    expect(part("a", ".body").hidden).toBe(true);
    part("a", ".full").click();
    expect([card("a").hasAttribute("maximized"), part("a", ".body").hidden, part("a", ".toggle").hidden]).toEqual([true, false, true]);
    document.body.insertAdjacentHTML("beforeend", `<div role="dialog"></div>`);
    const esc = () => window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    esc();
    expect(card("a").hasAttribute("maximized")).toBe(true);
    document.querySelector('[role="dialog"]')?.remove();
    esc();
    expect([card("a").hasAttribute("maximized"), part("a", ".body").hidden]).toEqual([false, true]);
  });

  it("is called by its title, in the page's language, also once that changes", async () => {
    document.body.innerHTML = `<lo9i-cards key="${key}"><lo9i-card name="a"><b slot="title">My  trip</b></lo9i-card></lo9i-cards>`;
    const toggle = () => document.querySelector("lo9i-card")?.shadowRoot?.querySelector(".toggle") as HTMLButtonElement;
    await Promise.resolve();
    expect(toggle().title).toBe("Collapse My trip");
    document.documentElement.lang = "es";
    await Promise.resolve();
    expect(toggle().title).toBe("Contraer My trip");
  });

  it("says the whole title where it's cut short, and has what goes under it only when there's some", async () => {
    const long = "A title far longer than its card is wide, and than what its buttons are called by, which stops at eighty";
    document.body.innerHTML = `<lo9i-cards id="parts" key="${key}"><lo9i-card name="a" heading="${long}"></lo9i-card></lo9i-cards>`;
    const title = part("a", "h2");
    const over = () => title.dispatchEvent(new Event("pointerenter"));
    over();
    expect(title.title).toBe("");
    vi.spyOn(title, "scrollWidth", "get").mockReturnValue(400);
    over();
    expect(title.title).toBe(long);
    expect(part("a", ".sub").hidden).toBe(true);
    card("a").insertAdjacentHTML("beforeend", `<p slot="sub">Under it</p>`);
    await Promise.resolve();
    expect(part("a", ".sub").hidden).toBe(false);
  });

  it("has its own tools at the end of its title bar, after the page's actions, and no room for them without any", () => {
    document.body.innerHTML = `<lo9i-cards id="parts" key="${key}"><lo9i-card name="a" full-screen></lo9i-card></lo9i-cards>`;
    const actions = part("a", '[name="actions"]');
    for (const tool of [".up", ".down", ".full"])
      expect(actions.compareDocumentPosition(part("a", tool)) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(part("a", ".tools").hidden).toBe(false);
    document.body.innerHTML = `<div id="parts"><lo9i-card name="a"></lo9i-card></div>`;
    expect(part("a", ".tools").hidden).toBe(true);
  });

  describe("its title bar, one line whatever its width", () => {
    const actions = `<input slot="actions" id="q" type="search" aria-label="Search bills"><span slot="actions" id="n" class="pill">12 bills</span>
      <button slot="actions" id="edit">Edit budget</button><button slot="actions" id="add">Add</button><button slot="actions" id="icon"></button>`;
    // The title's icons and 80px of words, and what each action takes with all the room.
    const WIDTHS: Record<string, number> = { q: 200, n: 60, edit: 110, add: 70, icon: 30 };
    const fits = () => ["q", "n", "edit", "add", "icon"].map((id) => document.getElementById(id)?.dataset.fit ?? "");

    async function inRoom(room: number): Promise<void> {
      vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(room);
      vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
        return new DOMRect(0, 0, WIDTHS[this.id] ?? (this.localName === "h2" ? 80 : 130), 20);
      });
      document.body.innerHTML = `<lo9i-cards id="parts" key="${key}"><lo9i-card name="a" heading="Bills">${actions}</lo9i-card></lo9i-cards>`;
      await Promise.resolve();
      await Promise.resolve();
    }

    it.each([
      ["all of it", 640, ["search", "", "", "", ""], [true, true]],
      ["a narrower search", 560, ["search", "", "", "", ""], [true, true]],
      ["the search as a button", 500, ["tucked", "", "", "", ""], [false, true]],
      ["the first controls in the menu, the main one last", 420, ["tucked", "", "tucked", "", ""], [false, false]],
      ["only what's small, its words cut short", 280, ["tucked", "cut", "tucked", "tucked", ""], [false, false]],
    ])("has %s", async (_, room, expected, [find, more]) => {
      await inRoom(room);
      expect(fits()).toEqual(expected);
      expect([part("a", ".find").hidden, part("a", ".more").hidden]).toEqual([find, more]);
    });

    it("opens its search over the title until it's left, and marks the button while something is searched", async () => {
      await inRoom(420);
      const q = document.getElementById("q") as HTMLInputElement;
      expect(part("a", ".find").title).toBe("Search bills");
      part("a", ".find").click();
      expect([q.dataset.fit, document.activeElement]).toEqual(["finding", q]);
      q.value = "rent";
      q.blur();
      await Promise.resolve();
      expect([q.dataset.fit, part("a", ".find").title, part("a", ".find").classList.contains("set")]).toEqual([
        "tucked",
        "Search bills: rent",
        true,
      ]);
    });

    it("shows in its menu what's tucked, but the search, and takes it back as it closes", async () => {
      await inRoom(280);
      const slots = () => ["q", "edit", "add", "icon"].map((id) => document.getElementById(id)?.slot);
      const toggle = (newState: string) => part("a", ".menu").dispatchEvent(Object.assign(new Event("beforetoggle"), { newState }));
      toggle("open");
      expect(slots()).toEqual(["actions", "more", "more", "actions"]);
      toggle("closed");
      expect(slots()).toEqual(["actions", "actions", "actions", "actions"]);
    });
  });

  it("stays where it is on the screen when the page gets shorter than where it's scrolled to, until it's scrolled up", () => {
    const page = document.documentElement;
    document.body.innerHTML = grid(key, ["last"]);
    const last = document.querySelector("lo9i-card") as HTMLElement;
    // A window 600px tall over 1000px, 400 of them the card's body.
    let scrolled = 400;
    const tall = () => (last.hasAttribute("collapsed") ? 600 : 1000) + (Number.parseFloat(page.style.paddingBottom) || 0);
    vi.spyOn(page, "clientHeight", "get").mockReturnValue(600);
    vi.spyOn(page, "scrollHeight", "get").mockImplementation(tall);
    vi.spyOn(page, "scrollTop", "get").mockImplementation(() => (scrolled = Math.min(scrolled, tall() - 600)));
    vi.spyOn(page, "scrollTop", "set").mockImplementation((to) => (scrolled = to));
    vi.spyOn(last, "getBoundingClientRect").mockImplementation(() => new DOMRect(0, 500 - page.scrollTop, 300, 50));
    (last.shadowRoot?.querySelector(".toggle") as HTMLButtonElement).click();
    expect([scrolled, page.style.paddingBottom]).toEqual([400, "400px"]);
    scrolled = 100;
    document.dispatchEvent(new Event("scroll"));
    expect(page.style.paddingBottom).toBe("100px");
    scrolled = 0;
    document.dispatchEvent(new Event("scroll"));
    expect(page.style.paddingBottom).toBe("");
  });

  it("says its own scrolling outside it, for a list that loads as it's scrolled", () => {
    document.body.innerHTML = '<lo9i-cards key="list"><lo9i-card name="a" heading="A" scrolls></lo9i-card></lo9i-cards>';
    const heard: EventTarget[] = [];
    const listen = (e: Event): void => void heard.push(e.target!);
    window.addEventListener("scroll", listen, { capture: true });
    const card = document.querySelector("lo9i-card")!;
    card.shadowRoot!.querySelector(".body")!.dispatchEvent(new Event("scroll"));
    window.removeEventListener("scroll", listen, { capture: true });
    expect(heard).toEqual([card]);
  });
});
