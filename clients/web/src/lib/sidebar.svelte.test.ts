import { afterEach, describe, expect, it, vi } from "vitest";

/** The sidebar and the side panel as a page loads them, in a browser that kept `stored`. */
async function loaded(stored: Map<string, string>) {
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => stored.set(key, value),
  });
  vi.resetModules();
  return import("./sidebar.svelte");
}

describe("what collapses at each side", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("starts whole and stays as it was left across reloads, each side apart", async () => {
    const stored = new Map<string, string>();
    const first = await loaded(stored);
    expect([first.sidebar.collapsed, first.sidePanel.collapsed]).toEqual([false, false]);
    first.sidePanel.toggle();
    const second = await loaded(stored);
    expect([second.sidebar.collapsed, second.sidePanel.collapsed]).toEqual([false, true]);
    second.sidePanel.toggle();
    expect((await loaded(stored)).sidePanel.collapsed).toBe(false);
  });

  it("keeps each plugin's list folded or not on its own", async () => {
    const stored = new Map<string, string>();
    const first = await loaded(stored);
    first.itemsList("hosts").toggle();
    expect(first.itemsList("hosts").collapsed).toBe(true);
    const second = await loaded(stored);
    expect([second.itemsList("hosts").collapsed, second.itemsList("projects").collapsed]).toEqual([true, false]);
  });
});
