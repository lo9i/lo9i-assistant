import { describe, expect, it } from "vitest";
import type { HomeSection } from "./api/types";
import {
  BUSY_ITEMS,
  CONVERSATIONS,
  cardColumns,
  columnsThatFit,
  dayOf,
  droppedAt,
  isWide,
  itemWhen,
  linked,
  moved,
  movedBefore,
  masonry,
  pulledColumns,
  updatedLabel,
  whileVisible,
  withCollapsed,
  withColumns,
  withCoded,
  withSection,
  withoutSection,
} from "./home";

const section = (id: string, title = id): HomeSection => ({
  id,
  title,
  prompt: `${title} today.`,
  plugins: [],
  columns: 0,
  collapsed: false,
  use_model: false,
  coded: false,
});

describe("an item's link", () => {
  it("is its url, and its subtitle is left as it is", () => {
    expect(linked({ subtitle: "366 points · 110 comments", url: "https://example.com/cnc" })).toEqual({
      subtitle: "366 points · 110 comments",
      url: "https://example.com/cnc",
    });
  });

  it("is taken out of the subtitle when it was written there, with its separator", () => {
    const item = { subtitle: "629 points · 139 comments · https://news.ycombinator.com/item?id=1", url: "" };
    expect(linked(item)).toEqual({ subtitle: "629 points · 139 comments", url: "https://news.ycombinator.com/item?id=1" });
    expect(linked({ subtitle: "https://a.example/x", url: "" })).toEqual({ subtitle: "", url: "https://a.example/x" });
  });

  it("is none for an item without an address", () => {
    expect(linked({ subtitle: "T2 E7, Ace of Spades", url: "" })).toEqual({ subtitle: "T2 E7, Ace of Spades", url: "" });
  });
});

describe("a card's width", () => {
  const busy = Array(BUSY_ITEMS + 1).fill({});

  it("is two columns only for a busy card", () => {
    expect(isWide(Array(BUSY_ITEMS).fill({}))).toBe(false);
    expect(isWide(busy)).toBe(true);
    expect(cardColumns({ columns: 0 }, [])).toBe(1);
    expect(cardColumns({ columns: 0 }, busy)).toBe(2);
  });

  it("is the one the user gave it, busy or not", () => {
    expect(cardColumns({ columns: 3 }, [])).toBe(3);
    expect(cardColumns({ columns: 1 }, busy)).toBe(1);
  });

  it("has the columns the page has room for, 320px each and 16px apart", () => {
    expect([0, 300, 655, 656, 991, 992, 1328, 1460].map((width) => columnsThatFit(width, 16))).toEqual([1, 1, 1, 2, 2, 3, 4, 4]);
  });

  it("takes a column more or less as its edge is pulled, then one per column", () => {
    expect([0, 11, 12, 347, 348].map((pulled) => pulledColumns(1, pulled, 320, 16, 4))).toEqual([1, 1, 2, 2, 3]);
    expect([-11, -12, -348].map((pulled) => pulledColumns(3, pulled, 320, 16, 4))).toEqual([3, 2, 1]);
    expect(pulledColumns(2, 900, 320, 16, 2)).toBe(2);
    expect(pulledColumns(1, -900, 320, 16, 4)).toBe(1);
  });

  it("is saved with its section", () => {
    expect(withColumns([section("a"), section("b")], "b", 2).map((s) => s.columns)).toEqual([0, 2]);
  });

  it("is folded and unfolded without changing the rest", () => {
    const folded = withCollapsed([section("a"), { ...section("b"), columns: 2 }], "b", true);
    expect(folded.map((s) => [s.columns, s.collapsed])).toEqual([
      [0, false],
      [2, true],
    ]);
    expect(withCollapsed(folded, "b", false)[1].collapsed).toBe(false);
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

describe("when an item is", () => {
  const today = "2026-10-22";

  it("shows only the time for today", () => {
    expect(itemWhen({ date: today, time: "09:00" }, today)).toBe("09:00");
    expect(itemWhen({ date: "", time: "21:30" }, today)).toBe("21:30");
    expect(itemWhen({ date: today, time: "" }, today)).toBe("Today");
  });

  it("names the days next to today and dates the others", () => {
    expect(itemWhen({ date: "2026-10-23", time: "21:00" }, today)).toBe("Tomorrow 21:00");
    expect(itemWhen({ date: "2026-10-21", time: "" }, today)).toBe("Yesterday");
    expect(itemWhen({ date: "2026-10-30", time: "" }, today)).toBe("Fri 30 Oct");
    expect(itemWhen({ date: "2026-10-01", time: "" }, today)).toBe("Thu 01 Oct");
  });

  it("is empty for an item without a day or a time", () => {
    expect(itemWhen({ date: "", time: "" }, today)).toBe("");
  });

  it("finds today in the browser's time zone", () => {
    expect(dayOf(new Date("2026-10-22T02:00:00Z"), "America/Argentina/Buenos_Aires")).toBe("2026-10-21");
    expect(dayOf(new Date("2026-10-22T02:00:00Z"), "UTC")).toBe("2026-10-22");
  });
});

describe("when Home was updated", () => {
  const now = new Date("2026-10-22T15:00:00Z");

  it("shows the time today and the day before", () => {
    expect(updatedLabel("2026-10-22T10:32:00+00:00", now, "UTC")).toBe("Updated 10:32");
    expect(updatedLabel("2026-10-21T18:05:00+00:00", now, "UTC")).toBe("Updated Wed 21 Oct 18:05");
  });

  it("is empty before the first refresh", () => {
    expect(updatedLabel("", now, "UTC")).toBe("");
  });
});

describe("editing the sections", () => {
  const sections = [section("a"), section("b"), section("c")];

  it("replaces an edited section and adds a new one at the end", () => {
    expect(withSection(sections, section("b", "Bills")).map((s) => s.title)).toEqual(["a", "Bills", "c"]);
    expect(withSection(sections, { ...section("", "New") }).map((s) => s.title)).toEqual(["a", "b", "c", "New"]);
  });

  it("removes one", () => {
    expect(withoutSection(sections, "b").map((s) => s.id)).toEqual(["a", "c"]);
  });

  it("adds a card built by code back at the end, once", () => {
    const added = withCoded(sections, CONVERSATIONS, "Conversations");
    expect(added.map((s) => s.id)).toEqual(["a", "b", "c", CONVERSATIONS]);
    expect(added[3]).toMatchObject({ title: "Conversations", plugins: [], columns: 0, coded: true });
    expect(withCoded(added, CONVERSATIONS, "Again")).toBe(added);
  });

  it("moves one up or down, and leaves the ends alone", () => {
    expect(moved(sections, "b", -1).map((s) => s.id)).toEqual(["b", "a", "c"]);
    expect(moved(sections, "b", 1).map((s) => s.id)).toEqual(["a", "c", "b"]);
    expect(moved(sections, "a", -1)).toBe(sections);
    expect(moved(sections, "c", 1)).toBe(sections);
  });

  it("drags one before another or to the end, keeping the others in order", () => {
    expect(movedBefore(sections, "c", "a").map((s) => s.id)).toEqual(["c", "a", "b"]);
    expect(movedBefore(sections, "a", "c").map((s) => s.id)).toEqual(["b", "a", "c"]);
    expect(movedBefore(sections, "a", null).map((s) => s.id)).toEqual(["b", "c", "a"]);
  });

  it("leaves them alone for a drop on itself, or of or on one that isn't there", () => {
    expect(movedBefore(sections, "b", "b")).toBe(sections);
    expect(movedBefore(sections, "gone", "a")).toBe(sections);
    expect(movedBefore(sections, "a", "gone")).toBe(sections);
  });
});

describe("following whether the page is visible", () => {
  class Page extends EventTarget {
    visibilityState: DocumentVisibilityState = "visible";
    show(state: DocumentVisibilityState): void {
      this.visibilityState = state;
      this.dispatchEvent(new Event("visibilitychange"));
    }
  }

  it("says when it shows and hides, and hides when stopped", () => {
    const page = new Page();
    const said: string[] = [];
    const stop = whileVisible(
      page,
      () => said.push("shown"),
      () => said.push("hidden"),
    );
    page.show("hidden");
    page.show("hidden");
    page.show("visible");
    stop();
    page.show("hidden");
    expect(said).toEqual(["shown", "hidden", "shown", "hidden"]);
  });

  it("waits for a page that starts hidden", () => {
    const page = new Page();
    page.visibilityState = "hidden";
    const said: string[] = [];
    const stop = whileVisible(
      page,
      () => said.push("shown"),
      () => said.push("hidden"),
    );
    stop();
    expect(said).toEqual([]);
  });
});
