// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ChatClient } from "$lib/chat/controller";
import type { Daemon } from "$lib/daemon.svelte";

const goto = vi.hoisted(() => vi.fn());
vi.mock("$app/navigation", () => ({ beforeNavigate: () => {}, goto }));
vi.mock("$app/paths", () => ({ resolve: (path: string) => `/app${path}` }));
vi.mock("$app/state", () => ({ page: { url: new URL("http://localhost/app/conversations/open") } }));
vi.mock("$lib/availableUpdates.svelte", () => ({ useUpdates: () => ({ data: [] }) }));
vi.mock("$lib/ui/quick/TextButton.svelte", () => ({ default: () => {} }));
vi.mock("$lib/ui/quick/VoiceButton.svelte", () => ({ default: () => {} }));
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

const { OpenChats } = await import("$lib/chat/openChats");
const { NoticeBoard } = await import("$lib/notices");
const { conversationLayout } = await import("$lib/conversationLayout.svelte");
const { besideOf, initial } = await import("$lib/chat/cardLayout");
const { default: PageWithDaemon } = await import("./PageWithDaemon.test.svelte");

// "trips" is a plugin page's, which the sidebar leaves out even open here.
const listed = ["t1", "t2", "trips"].map((id) => ({
  thread_id: id,
  title: `Talk ${id}`,
  updated_at: "2026-01-01",
  page: id === "trips" ? "trips" : "",
}));

/** Answers `answers`' calls, by "group.method", and an empty list for any other. */
function clientAnswering(answers: Record<string, unknown>): Daemon["client"] {
  const group = (name: string) => new Proxy({}, { get: (_, method) => async () => answers[`${name}.${String(method)}`] ?? [] });
  return new Proxy({}, { get: (_, name) => group(String(name)) }) as Daemon["client"];
}

const chatClient = (part: string | null) =>
  ({
    clientId: part ?? "me",
    inboxThread: async () => "inbox",
    resumeThread: async () => {},
    leaveThread: async () => {},
    conversations: { live: async () => ({ messages: [], runs: [] }), approvals: async () => [] },
  }) as unknown as ChatClient;

let page: ReturnType<typeof mount>;
async function opened(...threads: string[]) {
  const notices = new NoticeBoard();
  const chats = await OpenChats.open(chatClient, "web", threads, 0, notices);
  const daemon = {
    client: clientAnswering({ "conversations.list": listed }),
    hub: { on: () => () => {}, onReconnect: () => () => {}, getConnection: () => null, subscribe: () => () => {} },
    notices,
    chats,
  } as unknown as Daemon;
  page = mount(PageWithDaemon, { target: document.body, props: { daemon } });
  flushSync();
  await vi.waitFor(() => expect(document.querySelector("main")!.textContent).toContain("Talk t1"));
  return chats;
}

const shown = () => document.querySelector("main")!.textContent!.trim();
const closeInSidebar = (id: string) => document.querySelector<HTMLElement>(`aside [aria-label="Close Talk ${id}"]`)!.click();

async function expectTheList(): Promise<void> {
  await vi.waitFor(() => expect(goto.mock.calls).toEqual([["/app/conversations", { replaceState: true }]]));
  expect(shown()).toBe("");
}

beforeEach(() => goto.mockClear());
afterEach(async () => {
  await unmount(page);
  conversationLayout.change(initial);
});

describe("the conversation page, its last conversation closed", () => {
  it("gives way to the list when it's closed in the sidebar", async () => {
    await opened("t1");
    closeInSidebar("t1");
    await expectTheList();
  });

  it("gives way to the list when it's closed with /close", async () => {
    const chats = await opened("t1");
    await chats.closeChat(chats.current!);
    await expectTheList();
  });

  it("gives way to the list, not to a plugin page's conversation open behind, which the sidebar doesn't list", async () => {
    const chats = await opened("t1", "trips");
    closeInSidebar("t1");
    await expectTheList();
    expect(chats.all()).toEqual([]);
  });

  it("does the same with /close", async () => {
    const chats = await opened("t1", "trips");
    await chats.closeChat(chats.current!);
    await expectTheList();
  });

  it("gives way to the list when the last of several side by side is closed", async () => {
    conversationLayout.change(besideOf(initial, "t1", "t2"));
    await opened("t1", "t2");
    closeInSidebar("t1");
    await vi.waitFor(() => expect(document.querySelector('aside [aria-label="Close Talk t1"]')).toBeNull());
    expect(goto).not.toHaveBeenCalled();
    closeInSidebar("t2");
    await expectTheList();
  });
});
