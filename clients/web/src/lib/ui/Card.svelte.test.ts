// @vitest-environment jsdom
import { createRawSnippet, flushSync, mount, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SettingsCards } from "$lib/settingsCards.svelte";
import Card from "./Card.svelte";

// The app's own list, over a daemon that answers what each test says.
const kept = vi.hoisted(() => ({ cards: null as unknown }));
vi.mock("$lib/settingsCards.svelte", async (original) => ({
  ...(await original<typeof import("$lib/settingsCards.svelte")>()),
  useSettingsCards: () => kept.cards,
}));

const collapse = vi.fn<(card: string, collapsed: boolean) => Promise<void>>();
const report = vi.fn();
const list = $state<{ data: string[] | undefined; error: string | null }>({ data: undefined, error: null });
let mounted: Record<string, unknown> | null = null;

beforeEach(() => {
  collapse.mockReset().mockResolvedValue();
  report.mockReset();
  Object.assign(list, { data: [], error: null });
  kept.cards = new SettingsCards({ collapse }, list, { report });
});

afterEach(() => {
  if (mounted) void unmount(mounted);
  mounted = null;
  location.hash = "";
  document.body.replaceChildren();
});

const text = (html: string) => createRawSnippet(() => ({ render: () => html }));

function shown(): HTMLElement {
  mounted = mount(Card, {
    target: document.body,
    props: { id: "model", title: "Model", sub: "Which one.", children: text("<p>Its fields</p>") },
  });
  flushSync();
  return document.querySelector<HTMLElement>("lo9i-card")!;
}
const chevron = (card: HTMLElement) => card.shadowRoot!.querySelector<HTMLButtonElement>(".toggle")!;
const body = (card: HTMLElement) => card.shadowRoot!.querySelector<HTMLElement>(".body")!;

describe("a card of Settings", () => {
  it("collapses with its chevron and is kept so, and expands again", async () => {
    const card = shown();
    expect(body(card).hidden).toBe(false);
    chevron(card).click();
    flushSync();
    expect(body(card).hidden).toBe(true);
    await vi.waitFor(() => expect(list.data).toEqual(["model"]));
    chevron(card).click();
    flushSync();
    expect(body(card).hidden).toBe(false);
    await vi.waitFor(() => expect(list.data).toEqual([]));
    expect(collapse.mock.calls).toEqual([
      ["model", true],
      ["model", false],
    ]);
  });

  it("shows as it was left, unseen until that's known", () => {
    list.data = undefined;
    const card = shown();
    expect(card.hasAttribute("waiting")).toBe(true);
    list.data = ["model", "usage"];
    flushSync();
    expect(card.hasAttribute("waiting")).toBe(false);
    expect(body(card).hidden).toBe(true);
    // Expanded in another browser.
    list.data = ["usage"];
    flushSync();
    expect(body(card).hidden).toBe(false);
  });

  it("shows expanded when what was collapsed can't be read", () => {
    Object.assign(list, { data: undefined, error: "No" });
    const card = shown();
    expect(card.hasAttribute("waiting")).toBe(false);
    expect(body(card).hidden).toBe(false);
  });

  it("goes back when it can't be saved, saying why", async () => {
    collapse.mockRejectedValue(new Error("No"));
    const card = shown();
    chevron(card).click();
    await vi.waitFor(() => expect(report).toHaveBeenCalledOnce());
    flushSync();
    expect(body(card).hidden).toBe(false);
  });

  it("opens for a link to it, once it's known to be collapsed, and can be collapsed again", async () => {
    list.data = undefined;
    location.hash = "#model";
    const card = shown();
    list.data = ["model"];
    flushSync();
    expect(body(card).hidden).toBe(false);
    await vi.waitFor(() => expect(list.data).toEqual([]));
    chevron(card).click();
    flushSync();
    expect(body(card).hidden).toBe(true);
    expect(collapse.mock.calls).toEqual([
      ["model", false],
      ["model", true],
    ]);
  });
});
