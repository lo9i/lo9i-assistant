// @vitest-environment jsdom
import { createRawSnippet, flushSync, mount, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CardLayout } from "$lib/card";
import { SettingsCards } from "$lib/settingsCards.svelte";
import CardGrid from "./CardGrid.svelte";

vi.stubGlobal(
  "ResizeObserver",
  class {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  },
);
await import("$lib/card");

// The app's own list, over a daemon that answers what each test says.
const kept = vi.hoisted(() => ({ cards: null as unknown }));
vi.mock("$lib/settingsCards.svelte", async (original) => ({
  ...(await original<typeof import("$lib/settingsCards.svelte")>()),
  useSettingsCards: () => kept.cards,
}));

const save = vi.fn<(tab: string, cards: CardLayout[]) => Promise<void>>();
const reset = vi.fn<(tab: string) => Promise<void>>();
const report = vi.fn();
const list = $state<{ data: Record<string, CardLayout[]> | undefined; error: string | null }>({ data: undefined, error: null });
let mounted: Record<string, unknown> | null = null;

const model = { id: "model", columns: 0, collapsed: false };
const spending = { id: "spending", columns: 0, collapsed: false };

beforeEach(() => {
  save.mockReset().mockResolvedValue();
  reset.mockReset().mockResolvedValue();
  report.mockReset();
  Object.assign(list, { data: {}, error: null });
  kept.cards = new SettingsCards({ save, reset }, list, { report });
});

afterEach(() => {
  if (mounted) void unmount(mounted);
  mounted = null;
  location.hash = "";
  document.body.replaceChildren();
});

const cards = createRawSnippet(() => ({
  render: () => `<lo9i-card name="model" heading="Model">A</lo9i-card>`,
  setup: (el) => el.insertAdjacentHTML("afterend", `<lo9i-card name="spending" heading="Spending">B</lo9i-card>`),
}));

const changed = vi.fn();
function shown(): HTMLElement {
  changed.mockReset();
  mounted = mount(CardGrid, { target: document.body, props: { tab: "model", label: "Model", children: cards, onchange: changed } });
  flushSync();
  return document.querySelector<HTMLElement>("lo9i-cards")!;
}
const card = (name: string) => document.querySelector<HTMLElement & { placed: { at: number } }>(`lo9i-card[name="${name}"]`)!;
const press = (name: string, button: string) => {
  card(name).shadowRoot!.querySelector<HTMLButtonElement>(button)!.click();
  flushSync();
};
const wayBack = () => document.querySelector("lo9i-cards")!.shadowRoot!.querySelector<HTMLElement>(".foot")!;

describe("the cards of a tab of Settings", () => {
  it("are moved and collapsed, the tab's layout kept", async () => {
    shown();
    expect(wayBack().hidden).toBe(true);
    press("spending", ".up");
    press("model", ".toggle");
    expect([card("spending").placed.at, card("model").placed.at]).toEqual([0, 1]);
    const layout = [spending, { ...model, collapsed: true }];
    await vi.waitFor(() => expect(list.data).toEqual({ model: layout }));
    // Two changes at once, saved as one.
    expect(save.mock.calls).toEqual([["model", layout]]);
    expect(changed).toHaveBeenLastCalledWith(layout);
  });

  it("show as they were left, unseen until that's known, and follow another browser", () => {
    list.data = undefined;
    const grid = shown();
    expect(grid.hasAttribute("waiting")).toBe(true);
    list.data = { model: [spending, { ...model, collapsed: true }], usage: [] };
    flushSync();
    expect(grid.hasAttribute("waiting")).toBe(false);
    expect([card("model").hasAttribute("collapsed"), card("model").placed.at]).toEqual([true, 1]);
    list.data = {};
    flushSync();
    expect([card("model").hasAttribute("collapsed"), card("model").placed.at]).toEqual([false, 0]);
  });

  it("show in the tab's own layout when theirs can't be read", () => {
    Object.assign(list, { data: undefined, error: "No" });
    expect(shown().hasAttribute("waiting")).toBe(false);
  });

  it("go back to the tab's own layout once the user says so", async () => {
    list.data = { model: [spending, model] };
    shown();
    expect(wayBack().hidden).toBe(false);
    wayBack().querySelector("button")!.click();
    flushSync();
    expect(reset).not.toHaveBeenCalled();
    [...document.querySelectorAll<HTMLButtonElement>('[role="dialog"] button')].at(-1)!.click();
    flushSync();
    expect([card("model").placed.at, wayBack().hidden]).toEqual([0, true]);
    await vi.waitFor(() => expect(list.data).toEqual({}));
    expect(reset).toHaveBeenCalledWith("model");
    expect(changed).toHaveBeenLastCalledWith(null);
  });

  it("go back to how they were when it can't be saved, saying why", async () => {
    save.mockRejectedValue(new Error("No"));
    shown();
    press("model", ".toggle");
    await vi.waitFor(() => expect(report).toHaveBeenCalledOnce());
    flushSync();
    expect(card("model").hasAttribute("collapsed")).toBe(false);
  });

  it("open for a link to one, once it's known to be collapsed, which can be collapsed again", async () => {
    list.data = undefined;
    location.hash = "#model";
    shown();
    list.data = { model: [{ ...model, collapsed: true }, spending] };
    flushSync();
    expect(card("model").hasAttribute("collapsed")).toBe(false);
    await vi.waitFor(() => expect(list.data).toEqual({ model: [model, spending] }));
    press("model", ".toggle");
    expect(card("model").hasAttribute("collapsed")).toBe(true);
  });
});
