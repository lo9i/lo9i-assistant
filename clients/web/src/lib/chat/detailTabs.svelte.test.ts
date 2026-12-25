import { describe, expect, it } from "vitest";
import type { Card } from "./backgroundWork";
import { detailTabs } from "./detailTabs.svelte";

const card = (key: string) => ({ key, title: key }) as Card;

describe("detail tabs", () => {
  it("open each item once, in its conversation, and closing the one shown goes back to the chat", () => {
    detailTabs.open("a", card("x"));
    detailTabs.open("a", card("y"));
    detailTabs.open("a", card("x"));
    expect([detailTabs.of("a").open.map((c) => c.key), detailTabs.of("a").shown]).toEqual([["x", "y"], "x"]);
    expect(detailTabs.of("b").shown).toBeNull();
    detailTabs.close("a", "y");
    expect(detailTabs.of("a").shown).toBe("x");
    detailTabs.close("a", "x");
    expect(detailTabs.of("a")).toEqual({ open: [], shown: null });
  });
});
