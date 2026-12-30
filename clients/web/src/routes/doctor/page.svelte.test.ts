// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Cause, DoctorPage } from "$lib/api/types";

const cause = (id: string, title: string): Cause => ({
  id,
  kind: "log",
  level: "ERROR",
  title,
  where: "lo9i/core/mcp/hub.py in _connect",
  count: 3,
  first: "2026-10-24T09:00:00+00:00",
  last: "2026-10-24T11:00:00+00:00",
  example: "",
  threads: [],
  change: "",
  before: 0,
});
const found: DoctorPage = {
  report: {
    day: "2026-10-24",
    at: "2026-10-24T12:00:00+00:00",
    whole_day: false,
    causes: [cause("aa", "First cause"), cause("bb", "Second cause")],
    gone: [],
    compared_with: "",
    context: { tokens: 1, window: 10, parts: [], too_large: false },
    known: 0,
    dismissed: [],
  },
  known: [],
  checking: false,
  repository: "/src/lo9i",
};
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  },
);
const shown = vi.hoisted(() => ({ page: null as unknown }));
const goto = vi.hoisted(() => vi.fn(async () => {}));
const send = vi.fn(async (_text: string, _files: File[]) => {});
const queue = vi.fn();
const chats = {
  startNew: vi.fn(async () => ({ getSnapshot: () => ({ threadId: "owner:new" }), send })),
  show: vi.fn(async () => "shown"),
  find: () => ({ queue }),
};
const client = {
  doctor: { markKnown: vi.fn(async () => found) },
  conversations: {
    workingOn: vi.fn(async (): Promise<{ threadId: string; title: string } | null> => null),
    keepWorkingOn: vi.fn(async () => {}),
    handTo: vi.fn(async () => ({})),
    agent: async () => ({ command: "claude" }),
  },
};
const notices = { report: vi.fn(), notify: vi.fn() };

vi.mock("$app/navigation", () => ({ goto }));
vi.mock("$app/paths", () => ({ resolve: (path: string) => `/app${path}` }));
vi.mock("$app/state", () => ({ page: { url: new URL("http://localhost/app/doctor") } }));
vi.mock("$lib/settingsCards.svelte", () => ({ useSettingsCards: () => ({ layout: () => null, keep: () => {} }) }));
vi.mock("$lib/ui/TopBar.svelte", () => ({ default: () => {} }));
vi.mock("$lib/ui/settings/SettingsTabs.svelte", () => ({ default: () => {} }));
vi.mock("$lib/daemon.svelte", () => ({
  resource: () => ({ data: shown.page }),
  useDaemon: () => ({ client, chats, notices }),
}));

const { default: Page } = await import("./+page.svelte");

let page: ReturnType<typeof mount> | null = null;
beforeEach(() => {
  vi.clearAllMocks();
  shown.page = found;
});
afterEach(() => {
  if (page) unmount(page);
  page = null;
});

const row = (index: number) => document.querySelectorAll<HTMLElement>("tbody tr")[index];
const button = (index: number, title: string) => row(index).querySelector<HTMLButtonElement>(`button[title=${title}]`);
function press(title: string): void {
  page = mount(Page, { target: document.body });
  button(1, title)!.click();
  flushSync();
}

describe("a cause's buttons on the Health page", () => {
  it("ignores it as Mark as known does, without picking its row", async () => {
    press("Ignore");
    expect(client.doctor.markKnown).toHaveBeenCalledExactlyOnceWith("bb");
    expect(row(0).classList.contains("selected")).toBe(true);
    expect(row(1).classList.contains("selected")).toBe(false);
  });

  it("has Claude Code address it in lo9i's checkout, in a new conversation, at once", async () => {
    press("Address");
    await vi.waitFor(() => expect(goto).toHaveBeenCalledWith("/app/conversations/open"));
    expect(client.conversations.handTo).toHaveBeenCalledWith("owner:new", "claude", "/src/lo9i");
    expect(client.conversations.keepWorkingOn).toHaveBeenCalledWith("lo9i:cause/bb", "owner:new");
    expect(send.mock.calls[0][0]).toContain("Second cause");
    expect(row(1).classList.contains("selected")).toBe(false);
    expect(notices.report).not.toHaveBeenCalled();
  });

  it("goes on in the conversation already working on it", async () => {
    client.conversations.workingOn.mockResolvedValueOnce({ threadId: "owner:old", title: "Fix" });
    press("Address");
    await vi.waitFor(() => expect(goto).toHaveBeenCalled());
    expect(chats.show).toHaveBeenCalledWith("owner:old");
    expect(queue).toHaveBeenCalledWith(expect.stringContaining("Second cause"), []);
    expect(chats.startNew).not.toHaveBeenCalled();
  });

  it("only ignores where lo9i's code isn't a git checkout", () => {
    shown.page = { ...found, repository: "" };
    page = mount(Page, { target: document.body });
    expect(button(0, "Address")).toBeNull();
    expect(button(0, "Ignore")).not.toBeNull();
  });
});
