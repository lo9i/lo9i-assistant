// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SCRIPT from "../../../../src/lo9i/daemon/page_assets/cards.js?raw";
import * as home from "./home";
import { PageCardsKeeper } from "./pageCards";
import { cardsAsked } from "./pages";

type Sums = Pick<typeof home, "MAX_COLUMNS" | "columnsThatFit" | "droppedAt" | "masonry" | "pulledColumns"> & {
  columnsOf: (columns: number | undefined, asked: string | undefined, available: number) => number;
  orderOf: (shown: string[], saved: { id: string }[] | null) => string[];
  reordered: (order: string[], shown: string[]) => string[];
};
type Script = { cards: ((asked: { grid: string; key: string }) => void) & { sums: Sums } };

// The script the daemon serves to pages, as a page runs it.
function script(): Script["cards"] {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe(): void {}
      disconnect(): void {}
    },
  );
  new Function(SCRIPT)();
  return (window as unknown as { lo9i: Script }).lo9i.cards;
}

describe("the pages' script (cards.js)", () => {
  const { sums } = script();

  it("lays cards out with the same sums as Home", () => {
    // The same numbers every time.
    let seed = 7;
    const pick = (most: number): number => (seed = (seed * 48271) % 2147483647) % most;
    expect(sums.MAX_COLUMNS).toBe(home.MAX_COLUMNS);
    for (let n = 0; n < 300; n++) {
      const ids = Array.from({ length: 1 + pick(8) }, (_, i) => `c${i}`);
      const [spans, heights] = [ids.map(() => 1 + pick(4)), ids.map(() => pick(600))];
      const available = 1 + pick(4);
      expect(sums.masonry(spans, heights, available, 16)).toEqual(home.masonry(spans, heights, available, 16));
      const at = { column: 1 + pick(4), row: pick(1500) };
      const dragged = ids[pick(ids.length)];
      expect(sums.droppedAt(ids, spans, heights, available, 16, dragged, at)).toEqual(
        home.droppedAt(ids, spans, heights, available, 16, dragged, at),
      );
      const width = pick(1700);
      expect(sums.columnsThatFit(width, 16)).toBe(home.columnsThatFit(width, 16));
      const pulled = width - 850;
      expect(sums.pulledColumns(1 + pick(4), pulled, 320, 16, available)).toBe(
        home.pulledColumns(1 + (seed % 4), pulled, 320, 16, available),
      );
    }
  });

  it("gives a card the user's width, else the page's", () => {
    expect(sums.columnsOf(3, "full", 4)).toBe(3);
    expect([1, 2, 3, 4].map((available) => sums.columnsOf(0, "half", available))).toEqual([1, 1, 1, 2]);
    expect(sums.columnsOf(0, "full", 3)).toBe(3);
    expect(sums.columnsOf(undefined, "2", 4)).toBe(2);
    expect(sums.columnsOf(undefined, undefined, 4)).toBe(1);
  });

  it("puts a card never placed after the one before it, and keeps the place of one that's gone", () => {
    expect(sums.orderOf(["a", "b", "c"], null)).toEqual(["a", "b", "c"]);
    expect(sums.orderOf(["new", "a", "b"], [{ id: "b" }, { id: "gone" }, { id: "a" }])).toEqual(["new", "b", "gone", "a"]);
    expect(sums.orderOf(["a", "new", "b"], [{ id: "b" }, { id: "a" }])).toEqual(["b", "a", "new"]);
    expect(sums.reordered(["b", "gone", "a"], ["a", "b"])).toEqual(["a", "gone", "b"]);
  });
});

describe("a page's cards", () => {
  const drawn = (): string[] =>
    [...document.querySelectorAll<HTMLElement>("#parts > [data-card]")]
      .sort((a, b) => Number(getComputedStyle(a).order) - Number(getComputedStyle(b).order))
      .map((el) => el.dataset.card ?? "");
  const card = (id: string) => `<section data-card="${id}"><header><h2>${id}</h2></header></section>`;

  beforeEach(() => {
    document.head.innerHTML = "";
    document.body.innerHTML = `<div id="parts">${["a", "b", "c"].map(card).join("")}</div>`;
  });

  // The script goes on watching the page: what changed is told to it before the page goes.
  afterEach(async () => {
    document.documentElement.innerHTML = "";
    await Promise.resolve();
  });

  it("move with their arrows, and stay moved when the page draws them again", async () => {
    script()({ grid: "#parts", key: "trip" });
    expect(drawn()).toEqual(["a", "b", "c"]);
    expect(document.querySelector(".lo9i-cards-foot")).toBeNull();
    document.querySelector<HTMLButtonElement>('[data-card="c"] button[title="Move up"]')?.click();
    expect(drawn()).toEqual(["a", "c", "b"]);
    expect(document.querySelector(".lo9i-cards-foot button")?.textContent).toContain("original layout");
    document.body.innerHTML = `<div id="parts">${["a", "b", "c"].map(card).join("")}</div>`;
    await Promise.resolve();
    expect(drawn()).toEqual(["a", "c", "b"]);
    expect(document.querySelectorAll(".lo9i-card-resize")).toHaveLength(3);
  });

  it("are resized by a short pull of their edge, also when the page draws them again meanwhile", async () => {
    document.documentElement.setPointerCapture = vi.fn();
    const at = (type: string, x: number) =>
      Object.assign(new MouseEvent(type, { clientX: x, button: 0, bubbles: true, cancelable: true }), { pointerId: 1 });
    const grid = () => document.querySelector<HTMLElement>("#parts") as HTMLElement;
    const wide = () => Object.defineProperty(grid(), "clientWidth", { value: 700, configurable: true });
    const edge = () => document.querySelector<HTMLElement>('[data-card="a"] > .lo9i-card-resize') as HTMLElement;
    wide();
    script()({ grid: "#parts", key: "trip" });
    expect(edge().title).toBe("Drag to make it wider");
    edge().dispatchEvent(at("pointerdown", 300));
    document.body.innerHTML = `<div id="parts">${["a", "b", "c"].map(card).join("")}</div>`;
    wide();
    await Promise.resolve();
    expect(edge().classList.contains("dragging")).toBe(true);
    window.dispatchEvent(at("pointermove", 320));
    window.dispatchEvent(at("pointerup", 320));
    expect(edge().getAttribute("aria-valuenow")).toBe("2");
    expect(edge().classList.contains("dragging")).toBe(false);
    expect(edge().title).toBe("Drag to make it narrower");
    expect(document.querySelector(".lo9i-cards-foot")).not.toBeNull();
  });

  it("fold down to their header with the chevron beside their title, kept with the layout until it's reset", async () => {
    const post = vi.fn();
    const app = { postMessage: post } as unknown as Window;
    vi.spyOn(window, "parent", "get").mockReturnValue(app);
    const origin = `${location.protocol}//${location.hostname}:${Number(location.port || 80) - 1}`;
    const say = (data: object) =>
      window.dispatchEvent(new MessageEvent("message", { data: { key: "trip", ...data }, origin, source: app }));
    const body = (id: string) => getComputedStyle(document.querySelector(`[data-card="${id}"] > p`) as Element).display;
    const toggle = (id: string) => document.querySelector<HTMLButtonElement>(`[data-card="${id}"] h2 > .lo9i-card-toggle`);
    const draw = () => {
      const whole = (id: string) => `<section data-card="${id}"><header><h2>${id}</h2></header><p>Body</p></section>`;
      document.body.innerHTML = `<div id="parts">${["a", "b"].map(whole).join("")}</div>`;
    };
    draw();
    script()({ grid: "#parts", key: "trip" });
    say({ type: "lo9i:cards:load", cards: [{ id: "a", columns: 2, collapsed: true }] });
    expect([body("a"), body("b")]).toEqual(["none", "block"]);
    expect(toggle("a")?.getAttribute("aria-expanded")).toBe("false");
    expect(toggle("a")?.title).toBe("Expand a");
    toggle("b")?.click();
    toggle("a")?.click();
    expect([body("a"), body("b")]).toEqual(["block", "none"]);
    const cards = [
      { id: "a", columns: 2, collapsed: false },
      { id: "b", columns: 0, collapsed: true },
    ];
    expect(post).toHaveBeenLastCalledWith({ type: "lo9i:cards:save", key: "trip", cards }, origin);
    draw();
    await Promise.resolve();
    expect(body("b")).toBe("none");
    say({ type: "lo9i:cards:reset", cards: null });
    expect(body("b")).toBe("block");
    vi.restoreAllMocks();
  });

  it("aren't dragged by their chevron", () => {
    script()({ grid: "#parts", key: "trip" });
    const drag = new Event("dragstart", { bubbles: true, cancelable: true });
    const header = vi.fn();
    document.querySelector("header")?.addEventListener("dragstart", header);
    document.querySelector(".lo9i-card-toggle")?.dispatchEvent(drag);
    expect(drag.defaultPrevented).toBe(true);
    expect(header).not.toHaveBeenCalled();
  });

  it("are laid out by naming the layout on their grid, also in one htmx brings later", () => {
    const month = (id: string) => `<div id="${id}" data-cards="bills">${["a", "b"].map(card).join("")}</div>`;
    document.body.innerHTML = month("cards-2026-10");
    script();
    expect(document.querySelectorAll("#cards-2026-10 .lo9i-card-resize")).toHaveLength(2);
    document.body.insertAdjacentHTML("beforeend", month("cards-2026-11"));
    document.dispatchEvent(new Event("htmx:load"));
    document.dispatchEvent(new Event("htmx:load"));
    expect(document.querySelectorAll("#cards-2026-11 .lo9i-card-resize")).toHaveLength(2);
  });

  it("move alike in every grid with the same key, with one way back", () => {
    const month = (id: string, cards: string[]) => `<div><div id="${id}">${cards.map(card).join("")}</div></div>`;
    document.body.innerHTML = month("parts", ["a", "b", "c"]) + month("next", ["b", "c", "d"]);
    const cards = script();
    cards({ grid: "#parts", key: "bills" });
    cards({ grid: "#next", key: "bills" });
    document.querySelector<HTMLButtonElement>('#next [data-card="c"] button[title="Move up"]')?.click();
    expect(drawn()).toEqual(["a", "c", "b"]);
    document.querySelector<HTMLButtonElement>('#parts [data-card="b"] button[title="Move up"]')?.click();
    expect(drawn()).toEqual(["a", "b", "c"]);
    expect(document.querySelectorAll(".lo9i-cards-foot")).toHaveLength(1);
    expect(document.querySelector("#next + .lo9i-cards-foot")).not.toBeNull();
  });

  it("still move once the page is drawn from its old HTML, as htmx does going back", async () => {
    script()({ grid: "#parts", key: "trip" });
    document.querySelector<HTMLButtonElement>('[data-card="c"] button[title="Move up"]')?.click();
    const old = document.body.innerHTML;
    document.body.innerHTML = old;
    await Promise.resolve();
    document.querySelector<HTMLButtonElement>('[data-card="c"] button[title="Move up"]')?.click();
    expect(drawn()).toEqual(["c", "a", "b"]);
    expect(document.querySelectorAll(".lo9i-card-resize, .lo9i-card-grip")).toHaveLength(6);
    expect(document.querySelectorAll(".lo9i-cards-foot")).toHaveLength(1);
  });
});

describe("cardsAsked", () => {
  const frame = {} as MessageEventSource;
  const origin = "http://127.0.0.1:8766";
  const asked = (data: unknown, source = frame, from = origin) => cardsAsked({ origin: from, source, data }, frame, origin);
  const cards = [{ id: "map", columns: 4, collapsed: true }];

  it("takes a layout to load, save or reset from the page's own frame", () => {
    expect(asked({ type: "lo9i:cards:load", key: "trip" })).toEqual({ load: "trip" });
    expect(asked({ type: "lo9i:cards:save", key: "trip", cards })).toEqual({ save: "trip", cards });
    const older = [{ id: "map", columns: 4 }];
    expect(asked({ type: "lo9i:cards:save", key: "trip", cards: older })).toMatchObject({ cards: [{ id: "map", collapsed: false }] });
    expect(asked({ type: "lo9i:cards:reset", key: "trip" })).toEqual({ reset: "trip" });
    expect(asked({ type: "lo9i:cards:load", key: "trip" }, {} as MessageEventSource)).toBeNull();
    expect(asked({ type: "lo9i:cards:load", key: "trip" }, frame, "http://evil.example")).toBeNull();
  });

  it("refuses the whole layout for a card that isn't one", () => {
    const save = (given: unknown, key = "trip") => asked({ type: "lo9i:cards:save", key, cards: given });
    expect(save([...cards, { id: "x", columns: 5 }])).toBeNull();
    expect(save([{ id: "../x", columns: 1 }])).toBeNull();
    expect(save([{ id: "x", columns: 1, collapsed: "yes" }])).toBeNull();
    expect(save([null])).toBeNull();
    expect(save("map")).toBeNull();
    expect(save(cards, "../trip")).toBeNull();
  });
});

describe("PageCardsKeeper", () => {
  it("answers in the order asked, going on after one that fails", async () => {
    const done: string[] = [];
    let saved: (() => void) | undefined;
    const client = {
      load: vi.fn(async () => (done.push("load"), null)),
      save: vi.fn(() => new Promise<void>((_, reject) => (saved = () => (done.push("save"), reject(new Error("away")))))),
      reset: vi.fn(async () => void done.push("reset")),
    };
    const keeper = new PageCardsKeeper(client);
    const save = keeper.answer("trips", { save: "trip", cards: [] });
    const load = keeper.answer("trips", { load: "trip" });
    const reset = keeper.answer("trips", { reset: "trip" });
    await vi.waitFor(() => expect(saved).toBeDefined());
    saved?.();
    await expect(save).rejects.toThrow("away");
    expect(await load).toEqual({ type: "lo9i:cards:load", key: "trip", cards: null });
    expect(await reset).toEqual({ type: "lo9i:cards:reset", key: "trip", cards: null });
    expect(done).toEqual(["save", "load", "reset"]);
    expect(client.save).toHaveBeenCalledWith("trips", "trip", []);
  });
});
