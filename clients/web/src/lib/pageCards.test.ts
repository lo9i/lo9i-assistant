import { describe, expect, it, vi } from "vitest";
import { PageCardsKeeper } from "./pageCards";
import { cardsAsked } from "./pages";

describe("cardsAsked", () => {
  const frame = {} as MessageEventSource;
  const origin = "http://127.0.0.1:8766";
  const asked = (data: unknown, source = frame, from = origin) => cardsAsked({ origin: from, source, data }, frame, origin);
  const cards = [{ id: "map", columns: 4, collapsed: true, column: 2, of_columns: 5 }];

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
    expect(save([{ id: "x", columns: 1, column: -1 }])).toBeNull();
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
