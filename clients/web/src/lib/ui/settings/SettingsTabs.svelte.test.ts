// @vitest-environment jsdom
import { flushSync, mount, tick, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EventHub } from "$lib/api/eventHub";
import { askPanel } from "$lib/sidebar.svelte";
import WithCard from "./SettingsTabs.fixture.svelte";

const fakes = vi.hoisted(() => ({
  pageQuestions: { conversation: vi.fn(), ask: vi.fn() },
  conversations: { approvals: vi.fn(), live: vi.fn(), list: vi.fn() },
  followRunBatches: vi.fn(),
  daemon: {} as Record<string, unknown>,
}));
vi.mock("$app/paths", () => ({ resolve: (path: string) => path }));
vi.mock("$lib/api/client", () => ({
  DaemonClient: class {
    constructor() {
      Object.assign(this, fakes);
    }
  },
}));
vi.mock("$lib/daemon.svelte", () => ({ useDaemon: () => fakes.daemon, resource: () => ({ data: undefined }) }));
vi.mock("$lib/availableUpdates.svelte", () => ({ useUpdates: () => ({ data: [] }) }));
vi.mock("$lib/ui/openConversation", () => ({ openConversation: vi.fn() }));

const TABS = "general memory model context audio plugins mcp skills system clients devices usage logs doctor".split(" ");
let shown: Record<string, unknown> | null = null;

async function settle(): Promise<void> {
  for (let i = 0; i < 30; i++) await tick();
  flushSync();
}
async function show(tab: string, tells = ""): Promise<{ tab: string }> {
  const props = $state({ tab, tells });
  shown = mount(WithCard, { target: document.body, props });
  await settle();
  return props;
}

beforeEach(() => {
  vi.resetAllMocks();
  Element.prototype.scrollTo = () => {};
  if (askPanel.collapsed) askPanel.toggle();
  fakes.daemon = { client: { clientId: "c" }, hub: new EventHub(), chats: {}, notices: { report: vi.fn(), notify: vi.fn() } };
  fakes.pageQuestions.conversation.mockResolvedValue(null);
  fakes.pageQuestions.ask.mockResolvedValue({ thread_id: "t1", run_id: "r1" });
  fakes.followRunBatches.mockImplementation(async function* () {});
});
afterEach(async () => {
  if (shown) await unmount(shown);
  document.body.replaceChildren();
});

async function ask(question: string): Promise<void> {
  const input = document.querySelector<HTMLTextAreaElement>(".panel textarea")!;
  input.value = question;
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  await settle();
}

describe("the Ask card on Settings", () => {
  it.each(TABS)("is on %s, with a conversation of its own", async (tab) => {
    await show(tab);
    expect(document.querySelectorAll(".panel")).toHaveLength(1);
    expect(fakes.pageQuestions.conversation).toHaveBeenCalledWith(`settings:${tab}`);
  });

  it("sends the question with what the page's cards say they show", async () => {
    await show("model", "Main model: opus");
    expect(document.querySelector(".panel h2")?.textContent).toBe("Model");
    await ask("Which one?");
    expect(fakes.pageQuestions.ask).toHaveBeenCalledWith("settings:model", "Which one?", [], "Settings → Model\nMain model: opus");
  });

  it("goes to the next tab's conversation when the tab changes", async () => {
    const props = await show("model");
    props.tab = "usage";
    await settle();
    expect(document.querySelector(".panel h2")?.textContent).toBe("Usage");
    expect(fakes.pageQuestions.conversation).toHaveBeenLastCalledWith("settings:usage");
    expect(document.querySelectorAll(".panel")).toHaveLength(1);
  });
});
