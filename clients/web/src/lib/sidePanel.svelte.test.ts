import { afterEach, describe, expect, it, vi } from "vitest";
import type { BackgroundItem } from "$lib/api/types";

/** The panels as a page loads them, in a browser `narrow` or not that kept `kept`. */
async function loaded(stored = new Map<string, string>(), narrow = false) {
  vi.stubGlobal("window", { matchMedia: () => ({ matches: narrow }) });
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => stored.set(key, value),
  });
  vi.resetModules();
  return { panels: (await import("./sidePanel.svelte")).sidePanels, stored };
}

function item(id: string, status: BackgroundItem["status"] = "running", kind: BackgroundItem["kind"] = "plugin"): BackgroundItem {
  return { id, kind, title: id, status, started_at: "2026-12-25T10:00:00Z", ended_at: "", by: "", step: "", result: "" };
}

describe("the side panel", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("stays closed with nothing in the background", async () => {
    const { panels } = await loaded();
    panels.noticed("a", []);
    expect(panels.isOpen("a")).toBe(false);
  });

  it("opens by itself on the tasks for each new item, once, in its conversation only", async () => {
    const { panels } = await loaded();
    panels.noticed("a", []);
    panels.noticed("a", [item("one")]);
    expect([panels.isOpen("a"), panels.tab("a"), panels.isOpen("b")]).toEqual([true, "tasks", false]);
    panels.close("a");
    panels.noticed("a", [item("one")]);
    panels.noticed("a", [item("one", "done")]);
    expect(panels.isOpen("a")).toBe(false);
    panels.noticed("a", [item("two"), item("one", "done")]);
    expect(panels.isOpen("a")).toBe(true);
  });

  it("stays closed after a reload, and while an item leaves the list for a moment", async () => {
    const { panels, stored } = await loaded();
    panels.noticed("a", [item("one")]);
    panels.close("a");
    const { panels: again } = await loaded(stored);
    again.noticed("a", [item("one")]);
    again.noticed("a", []);
    again.noticed("a", [item("one")]);
    expect(again.isOpen("a")).toBe(false);
  });

  it("doesn't open for what ended before the page showed the conversation, but does for a quick one that ends while it shows", async () => {
    const { panels } = await loaded();
    panels.noticed("a", [item("old", "done")]);
    expect(panels.isOpen("a")).toBe(false);
    panels.noticed("a", [item("quick", "done"), item("old", "done")]);
    expect(panels.isOpen("a")).toBe(true);
  });

  it("opens when a check is scheduled, not again when it runs", async () => {
    const { panels } = await loaded();
    panels.noticed("a", [item("c", "scheduled", "follow_up")]);
    expect(panels.isOpen("a")).toBe(true);
    panels.close("a");
    panels.noticed("a", [item("r", "running", "follow_up")]);
    expect(panels.isOpen("a")).toBe(false);
  });

  it("leaves the files showing when something new starts while they're open", async () => {
    const { panels } = await loaded();
    panels.show("a", "files");
    panels.noticed("a", [item("one")]);
    expect([panels.isOpen("a"), panels.tab("a")]).toEqual([true, "files"]);
  });

  it("opens only when asked on a narrow screen, where it covers the chat", async () => {
    const { panels: wide, stored } = await loaded();
    wide.show("a", "tasks");
    const { panels } = await loaded(stored, true);
    panels.noticed("a", [item("one")]);
    expect(panels.isOpen("a")).toBe(false);
    panels.show("a", "tasks");
    expect(panels.isOpen("a")).toBe(true);
  });

  it("forgets the oldest conversations' past a few hundred", async () => {
    const { panels, stored } = await loaded();
    for (let i = 0; i < 205; i++) panels.show(`c${i}`, "tasks");
    const kept = Object.keys(JSON.parse(stored.get("lo9i.sidePanels") ?? ""));
    expect([kept.length, kept[0]]).toEqual([200, "c5"]);
  });
});
