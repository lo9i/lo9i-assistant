import { afterEach, describe, expect, it, vi } from "vitest";

/** The panels as a page loads them, in a browser that kept `stored`. */
async function loaded(stored = new Map<string, string>()) {
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => stored.set(key, value),
    removeItem: (key: string) => stored.delete(key),
  });
  vi.resetModules();
  return { panels: (await import("./sidePanel.svelte")).sidePanels, stored };
}

describe("the side panel", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows the agents until another tab is picked, in that conversation only, and keeps the tab across reloads", async () => {
    const { panels, stored } = await loaded();
    expect(panels.tab("a")).toBe("agents");
    panels.show("a", "files");
    const { panels: again } = await loaded(stored);
    expect([again.tab("a"), again.tab("b")]).toEqual(["files", "agents"]);
    again.show("b", "context");
    expect((await loaded(stored)).panels.tab("b")).toBe("context");
  });

  it("forgets what was kept while it could be closed", async () => {
    const { panels, stored } = await loaded(new Map([["lo9i.sidePanels", '{"a":{"open":false,"tab":"files","seen":[]}}']]));
    expect(panels.tab("a")).toBe("agents");
    expect(stored.has("lo9i.sidePanels")).toBe(false);
  });

  it("forgets the oldest conversations' past a few hundred", async () => {
    const { panels, stored } = await loaded();
    for (let i = 0; i < 205; i++) panels.show(`c${i}`, "files");
    const kept = Object.keys(JSON.parse(stored.get("lo9i.sideTabs") ?? ""));
    expect([kept.length, kept[0]]).toEqual([200, "c5"]);
  });
});
