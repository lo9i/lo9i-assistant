// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Conversation, Page } from "$lib/api/types";
import type { Daemon } from "$lib/daemon.svelte";

const at = vi.hoisted(() => ({ url: new URL("http://localhost/app/conversations") }));
vi.mock("$app/navigation", () => ({ goto: vi.fn() }));
vi.mock("$app/paths", () => ({ resolve: (path: string) => `/app${path}` }));
vi.mock("$app/state", () => ({ page: at }));
vi.mock("$lib/ui/TopBar.svelte", () => ({ default: () => {} }));
const preview = vi.hoisted(() => ({ props: null as { conversation: Conversation | null } | null }));
vi.mock("$lib/ui/chat/ConversationPreview.svelte", () => ({
  default: (_anchor: unknown, props: { conversation: Conversation | null }) => void (preview.props = props),
}));

const cards = vi.hoisted(() => ({ shown: [] as string[] }));
vi.mock("$lib/ui/chat/board/ConversationCard.svelte", () => ({
  default: (_anchor: unknown, props: { title: string }) => void cards.shown.push(props.title),
}));

const { conversationLayout } = await import("$lib/conversationLayout.svelte");
const { initial } = await import("$lib/chat/cardLayout");
const { default: PageWithDaemon } = await import("./PageWithDaemon.test.svelte");

const conversation = (n: number, extra: Partial<Conversation> = {}) =>
  ({ thread_id: `t${n}`, title: `Talk ${n}`, started_at: "2026-01-01", updated_at: "2026-01-01", ...extra }) as Conversation;

let all: Conversation[] = [];
const load = vi.fn(async (query: string, { offset, limit }: Page) =>
  all.filter((c) => !c.page && c.title.includes(query)).slice(offset, offset + limit),
);
const listeners = new Set<() => void>();
const daemon = {
  client: {
    conversations: { page: load, get: async (id: string) => all.find((c) => c.thread_id === id) ?? null },
    clients: { list: async () => [] },
    devices: { list: async () => [] },
    runs: { inProgress: async () => [] },
    tasks: { running: async () => [] },
    identity: { name: async () => "lo9i" },
  },
  chats: { subscribe: () => () => {}, getSnapshot: () => ({ chats: [], activeKey: null }) },
  hub: {
    on: (kinds: string[], heard: () => void) => {
      if (kinds.includes("conversations")) listeners.add(heard);
      return () => listeners.delete(heard);
    },
    onReconnect: () => () => {},
  },
  notices: { report: vi.fn(), notify: vi.fn() },
} as unknown as Daemon;

/** The end of the list, which the test scrolls to. */
let scrolled: (inSight: boolean) => void = () => {};
class Observer {
  constructor(seen: (entries: { isIntersecting: boolean }[]) => void) {
    scrolled = (inSight) => seen([{ isIntersecting: inSight }]);
  }
  observe(): void {}
  disconnect(): void {}
}

const titles = () => [...document.querySelectorAll("tbody .title")].map((e) => e.textContent);
const shown = () => preview.props?.conversation?.thread_id;
let page: ReturnType<typeof mount>;
async function open(search = ""): Promise<void> {
  at.url = new URL(`http://localhost/app/conversations${search}`);
  page = mount(PageWithDaemon, { target: document.body, props: { daemon } });
  flushSync();
  await vi.waitFor(() => expect(titles().length).toBeGreaterThan(0));
}

beforeEach(() => {
  vi.stubGlobal("IntersectionObserver", Observer);
  all = Array.from({ length: 45 }, (_, i) => conversation(i));
  load.mockClear();
  preview.props = null;
});
afterEach(() => {
  void unmount(page);
  conversationLayout.change(initial);
  vi.unstubAllGlobals();
});

describe("the list of conversations", () => {
  it("loads 20, then the next 20 each time its end is reached", async () => {
    await open();
    expect(titles()).toHaveLength(20);
    expect(load.mock.calls).toEqual([["", { offset: 0, limit: 20 }]]);
    scrolled(true);
    scrolled(false);
    await vi.waitFor(() => expect(titles()).toHaveLength(40));
    scrolled(true);
    await vi.waitFor(() => expect(titles()).toHaveLength(45));
    expect(load).toHaveBeenCalledTimes(3);
  });

  it("finds one it hasn't loaded, asking the daemon", async () => {
    await open();
    const input = document.querySelector("input")!;
    input.value = "Talk 44";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await vi.waitFor(() => expect(titles()).toEqual(["Talk 44"]));
    expect(load).toHaveBeenLastCalledWith("Talk 44", { offset: 0, limit: 20 });
  });

  it("shows a change and a new conversation, keeping as many as it had loaded", async () => {
    await open();
    scrolled(true);
    scrolled(false);
    await vi.waitFor(() => expect(titles()).toHaveLength(40));
    all = [conversation(99, { title: "New", unread: true }), conversation(0, { title: "Renamed" }), ...all.slice(1)];
    listeners.forEach((heard) => heard());
    await vi.waitFor(() => expect(titles().slice(0, 3)).toEqual(["New", "Renamed", "Talk 1"]));
    expect(titles()).toHaveLength(40);
    expect(document.querySelector("tbody tr .pill--accent")).not.toBeNull();
  });

  it("opens the one a link picks when it isn't loaded, or is a plugin page's", async () => {
    await open("?c=t44");
    await vi.waitFor(() => expect(shown()).toBe("t44"));
    await unmount(page);
    all[44] = conversation(44, { page: "trips" });
    await open("?c=t44");
    await vi.waitFor(() => expect(shown()).toBe("t44"));
  });

  it("shows the newest when the one a link picks is gone", async () => {
    await open("?c=gone");
    await vi.waitFor(() => expect(shown()).toBe("t0"));
  });
});

describe("the conversations as cards", () => {
  it("load as the list does, the user's order first and older ones they never placed after it", async () => {
    conversationLayout.change({ ...initial, view: "cards", order: ["t2", "t30", "t0"], orderedAt: Date.parse("2026-06-01") });
    all.unshift(conversation(99, { title: "New", started_at: "2026-07-01" }));
    cards.shown = [];
    page = mount(PageWithDaemon, { target: document.body, props: { daemon } });
    flushSync();
    await vi.waitFor(() => expect(cards.shown).toHaveLength(20));
    expect(cards.shown.slice(0, 4)).toEqual(["New", "Talk 2", "Talk 0", "Talk 1"]);
    scrolled(true);
    scrolled(false);
    await vi.waitFor(() => expect(cards.shown).toHaveLength(40));
    const slots = document.querySelectorAll(".slot");
    expect(slots).toHaveLength(40);
  });
});
