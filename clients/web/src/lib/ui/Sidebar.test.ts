import { render } from "svelte/server";
import { describe, expect, it, vi } from "vitest";
import type { ChatSnapshot } from "$lib/chat/controller";
import type { OpenChatsSnapshot } from "$lib/chat/openChats";
import { empty } from "$lib/chat/transcript";

const state = (threadId: string): ChatSnapshot => ({
  threadId,
  inboxId: "inbox",
  transcript: empty,
  busy: false,
  mirroring: false,
  approval: null,
  queued: [],
});
const quick = { subscribe: () => () => {}, getSnapshot: () => state("inbox") };
const daemon = vi.hoisted(() => ({
  open: { chats: [], activeKey: null, moving: null } as OpenChatsSnapshot,
  // What each of the client's calls the sidebar loads answers, by "group.method"; [] for the rest.
  loaded: {} as Record<string, unknown>,
}));
// A client whose every call answers what `daemon.loaded` says for it.
const client = new Proxy(
  {},
  { get: (_, group) => new Proxy({}, { get: (_, method) => () => daemon.loaded[`${String(group)}.${String(method)}`] ?? [] }) },
);

vi.mock("$app/navigation", () => ({ goto: vi.fn() }));
vi.mock("$app/paths", () => ({ resolve: (path: string) => `/app${path}` }));
vi.mock("$app/state", () => ({ page: { url: new URL("http://localhost/app/conversations") } }));
vi.mock("$lib/daemon.svelte", () => ({
  resource: (load: (c: unknown) => unknown) => {
    const data = load(client);
    return { data: data instanceof Promise ? undefined : data };
  },
  external: (_subscribe: unknown, get: () => unknown) => ({ current: get() }),
  useDaemon: () => ({
    chats: { subscribe: () => () => {}, getSnapshot: () => daemon.open },
    voice: quick,
    text: quick,
    hub: { on: () => () => {} },
  }),
}));
// The app shell's shared list of plugin updates, from the same client.
vi.mock("$lib/availableUpdates.svelte", () => ({
  useUpdates: () => ({
    get data() {
      return daemon.loaded["repositories.updates"] ?? [];
    },
  }),
}));

const { default: Sidebar } = await import("./Sidebar.svelte");

const { itemsList } = await import("$lib/sidebar.svelte");

const closeButtons = (body: string) => body.match(/aria-label="Close [^"]*"/g) ?? [];

describe("Sidebar", () => {
  it("lets the last open conversation be closed too", () => {
    daemon.open = { chats: [{ key: "", state: state("t1") }], activeKey: "", moving: null };
    const { body } = render(Sidebar, { props: { name: "lo9i" } });
    expect(closeButtons(body)).toHaveLength(1);
  });

  it("lists nothing under Chat with none open", () => {
    daemon.open = { chats: [], activeKey: null, moving: null };
    const { body } = render(Sidebar, { props: { name: "lo9i" } });
    expect(body).not.toContain('class="open"');
    expect(closeButtons(body)).toEqual([]);
  });

  it("links to the page of every conversation's subagents", () => {
    daemon.open = { chats: [], activeKey: null, moving: null };
    const { body } = render(Sidebar, { props: { name: "lo9i" } });
    expect(body).toContain('href="/app/subagents"');
  });

  it("leaves Devices and Usage to Settings, whose tabs they are", () => {
    daemon.open = { chats: [], activeKey: null, moving: null };
    const { body } = render(Sidebar, { props: { name: "lo9i" } });
    expect(body).toContain('href="/app/settings"');
    expect(body).not.toMatch(/href="\/app\/(devices|usage)"/);
  });

  it("offers an app's update on its icon, saying the versions", () => {
    daemon.open = { chats: [], activeKey: null, moving: null };
    daemon.loaded = {
      "mcp.servers": [{ name: "watchlist", page: true, enabled: true, icon: null }],
      "repositories.updates": [{ kind: "server", name: "watchlist", installed_version: "1.0.0", version: "1.1.0" }],
    };
    const { body } = render(Sidebar, { props: { name: "lo9i" } });
    expect(body).toContain('class="app-update');
    expect(body).toContain("Update available: 1.0.0 → 1.1.0. Click to update.");
  });

  it("shows the count an app's plugin gives beside it, labeled as the plugin says", () => {
    daemon.loaded = {
      "mcp.servers": [
        { name: "expenses", page: true, enabled: true, icon: null, badge: true },
        { name: "watchlist", page: true, enabled: true, icon: null, badge: false },
      ],
      "mcp.badges": { badges: [{ name: "expenses", count: 2, label: "2 bills due today" }], next_day_in: 3600 },
    };
    const { body } = render(Sidebar, { props: { name: "lo9i" } });
    expect(body.match(/class="badge[^"]*"/g)).toHaveLength(1);
    expect(body).toMatch(/aria-label="2 bills due today"[^>]*>2<\/span>/);
  });

  it("names its pages itself, never with the browser's slow title", () => {
    daemon.open = { chats: [{ key: "", state: state("t1") }], activeKey: "", moving: null };
    daemon.loaded = { "mcp.servers": [{ name: "hosts", page: true, enabled: true, icon: null }] };
    const { body } = render(Sidebar, { props: { name: "lo9i" } });
    expect(body).toContain("Hosts</span>");
    expect(body).not.toContain(" title=");
  });

  it("asks for no counts when no app's plugin counts anything", () => {
    daemon.loaded = {
      "mcp.servers": [{ name: "watchlist", page: true, enabled: true, icon: null, badge: false }],
      "mcp.badges": { badges: [{ name: "watchlist", count: 2, label: "" }], next_day_in: 3600 },
    };
    const { body } = render(Sidebar, { props: { name: "lo9i" } });
    expect(body).not.toContain('class="badge');
  });

  it("lists what an app's page holds under it, a few and how many more", () => {
    const items = Array.from({ length: 10 }, (_, i) => ({ id: `h${i}`, name: `host-${i}`, path: `open/h${i}`, about: "" }));
    daemon.open = { chats: [], activeKey: null, moving: null };
    daemon.loaded = {
      "mcp.servers": [
        { name: "hosts", page: true, enabled: true, icon: null, page_items: true },
        { name: "watchlist", page: true, enabled: true, icon: null, page_items: false },
      ],
      "mcp.pageItems": items,
    };
    const listed = () => render(Sidebar, { props: { name: "lo9i" } }).body;
    expect(listed().match(/host-\d/g)).toEqual(items.slice(0, 8).map((i) => i.name));
    expect(listed()).toContain("2 more…");
    expect(listed().match(/aria-expanded="true"[^>]*aria-label="Hide Hosts's list"|aria-label="Hide Hosts's list"/g)).toHaveLength(1);
    itemsList("hosts").toggle();
    expect(listed()).not.toContain("host-0");
    expect(listed()).toContain("Show Hosts's list");
    itemsList("hosts").toggle();
  });

  it("shows no update on an app that has none", () => {
    daemon.loaded = { "mcp.servers": [{ name: "watchlist", page: true, enabled: true, icon: null }] };
    const { body } = render(Sidebar, { props: { name: "lo9i" } });
    expect(body).toContain("Watchlist");
    expect(body).not.toContain("app-update");
  });
});
