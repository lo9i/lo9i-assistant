// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CardLayout } from "./card";

vi.stubGlobal(
  "ResizeObserver",
  class {
    observe(): void {}
    disconnect(): void {}
  },
);
await import("./card");

type Placed = { column: number; span: number; row: number; rows: number };
type Sums = {
  columnsThatFit: (width: number, gap: number) => number;
  pulledColumns: (from: number, pulled: number, column: number, gap: number, available: number) => number;
  masonry: (spans: number[], wholes: number[], available: number, gap: number, heights?: number[]) => Placed[];
  filled: (wholes: number[], available: number, gap: number) => number[];
  droppedAt: (
    ids: string[],
    spans: number[],
    heights: number[],
    available: number,
    gap: number,
    dragged: string,
    at: { column: number; row: number },
  ) => { before: string | null; mark: { id: string; after: boolean } | null };
  columnsOf: (columns: number | undefined, asked: string | undefined, available: number) => number;
  orderOf: (shown: string[], saved: { id: string }[] | null) => string[];
  reordered: (order: string[], shown: string[]) => string[];
};
type Card = HTMLElement & { placed: Placed & { at: number; dragging: boolean } };
type Grid = HTMLElement & { layout: CardLayout[] | null };

const { columnsOf, columnsThatFit, droppedAt, filled, masonry, orderOf, pulledColumns, reordered } = (
  customElements.get("lo9i-cards") as unknown as { sums: Sums }
).sums;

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

  it("fills one column after another, as even as their order allows", () => {
    expect(filled([100, 100, 100, 100], 2, 10)).toEqual([0, 0, 1, 1]);
    expect(filled([300, 100, 100, 50], 3, 10)).toEqual([0, 1, 1, 1]);
    expect(filled([300, 100, 100], 1, 10)).toEqual([0, 0, 0]);
    expect(filled([10, 20], 4, 10)).toEqual([0, 1]);
    expect(filled([], 3, 10)).toEqual([]);
  });
});

describe("a card dropped on the masonry grid", () => {
  // Two columns 16px apart: a tall in the first, b and c short in the second.
  const ids = ["a", "b", "c"];
  const drop = (dragged: string, column: number, row: number) => droppedAt(ids, [1, 1, 1], [300, 100, 80], 2, 16, dragged, { column, row });

  it("goes where masonry lays it closest to the drop, under a short column's last card or at a column's top", () => {
    // b dropped under c: after it, the end.
    expect(drop("b", 2, 90)).toEqual({ before: null, mark: { id: "c", after: true } });
    // b dropped at the top of the first column: first, a moving to the second.
    expect(drop("b", 1, 1)).toEqual({ before: "a", mark: { id: "c", after: false } });
  });

  it("stays where it is when it's dropped where it is", () => {
    expect(drop("b", 2, 1)).toEqual({ before: "c", mark: { id: "c", after: false } });
    expect(drop("c", 2, 117)).toEqual({ before: null, mark: { id: "b", after: true } });
  });
});

describe("a card's width and place", () => {
  it("gives a card the user's width, else the page's", () => {
    expect(columnsOf(3, "full", 4)).toBe(3);
    expect([1, 2, 3, 4].map((available) => columnsOf(0, "half", available))).toEqual([1, 1, 1, 2]);
    expect(columnsOf(0, "full", 3)).toBe(3);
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
    // Its owner has its own way back.
    expect(foot().hidden).toBe(true);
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
    part("c", ".up").click();
    part("c", ".up").click();
    expect(places().map(([column]) => column)).toEqual([2, 1, 1]);
  });

  it("only places its cards when it's fixed, each keeping whether it's collapsed", () => {
    document.body.innerHTML = `<lo9i-cards id="parts" fixed>${["a", "b"].map(html).join("")}</lo9i-cards>`;
    expect([".grip", ".move", ".resize"].map((selector) => part("a", selector).hidden)).toEqual([true, true, true]);
    const told: boolean[] = [];
    card("a").addEventListener("collapsechange", (e) => told.push((e as CustomEvent<boolean>).detail));
    part("a", ".toggle").click();
    expect([told, card("a").hasAttribute("collapsed"), card("b").hasAttribute("collapsed")]).toEqual([[true], true, false]);
    expect(card("a").placed.at).toBe(0);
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
    expect(part("a", ".full").parentElement?.hidden).toBe(true);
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
    document.body.innerHTML = `<lo9i-card><b slot="title">My  trip</b></lo9i-card>`;
    const toggle = () => document.querySelector("lo9i-card")?.shadowRoot?.querySelector(".toggle") as HTMLButtonElement;
    await Promise.resolve();
    expect(toggle().title).toBe("Collapse My trip");
    document.documentElement.lang = "es";
    await Promise.resolve();
    expect(toggle().title).toBe("Contraer My trip");
  });

  it("only collapses on its own, kept with its key when it has one", () => {
    const own = () => document.querySelector("lo9i-card") as HTMLElement;
    const inside = (selector: string) => own().shadowRoot?.querySelector(selector) as HTMLButtonElement;
    const drawIt = () => (document.body.innerHTML = `<lo9i-card key="${key}" heading="Alone">Body</lo9i-card>`);
    drawIt();
    expect([".grip", ".move", ".resize"].map((selector) => inside(selector).hidden)).toEqual([true, true, true]);
    inside(".toggle").click();
    expect(inside(".body").hidden).toBe(true);
    drawIt();
    expect(inside(".body").hidden).toBe(true);
    document.body.innerHTML = `<lo9i-card heading="Alone">Body</lo9i-card>`;
    inside(".toggle").click();
    expect(own().hasAttribute("collapsed")).toBe(true);
  });

  it("stays where it is on the screen when the page gets shorter than where it's scrolled to, until it's scrolled up", () => {
    const page = document.documentElement;
    document.body.innerHTML = `<lo9i-card heading="Last">Body</lo9i-card>`;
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

  it("tells whoever keeps it that it was collapsed, and follows the attribute they set", () => {
    document.body.innerHTML = `<lo9i-card heading="Alone" collapsed>Body</lo9i-card>`;
    const card = document.querySelector("lo9i-card") as HTMLElement;
    const body = card.shadowRoot?.querySelector(".body") as HTMLElement;
    const told: boolean[] = [];
    card.addEventListener("collapsechange", (e) => told.push((e as CustomEvent<boolean>).detail));
    expect(body.hidden).toBe(true);
    card.removeAttribute("collapsed");
    expect(body.hidden).toBe(false);
    (card.shadowRoot?.querySelector(".toggle") as HTMLButtonElement).click();
    expect(told).toEqual([true]);
  });
});
