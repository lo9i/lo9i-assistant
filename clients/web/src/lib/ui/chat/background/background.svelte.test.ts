// @vitest-environment jsdom
import { flushSync, mount, unmount, type Component } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AgentSubagent, BackgroundItem } from "$lib/api/types";
import { cards, type Card } from "$lib/chat/backgroundWork";
import DetailTabs from "../DetailTabs.svelte";
import RightPanel from "../RightPanel.svelte";
import BackgroundButton from "./BackgroundButton.svelte";
import WorkDetail from "./WorkDetail.svelte";

vi.mock("$lib/daemon.svelte", async (actual) => ({
  ...(await actual<typeof import("$lib/daemon.svelte")>()),
  useDaemon: () => ({
    client: { folders: { home: async () => ({ root: "/home/me", entries: [], truncated: false }) } },
    hub: { on: () => () => {}, onReconnect: () => () => {} },
    notices: {},
  }),
  resource: () => ({ data: false, error: null }),
}));

const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

function item(id: string, status: BackgroundItem["status"], fields: Partial<BackgroundItem> = {}): BackgroundItem {
  return { id, kind: "plugin", title: id, status, started_at: minutesAgo(5), ended_at: "", by: "", step: "", result: "", ...fields };
}

const fromAgent: AgentSubagent = {
  id: "call1",
  thread_id: "t",
  session_id: "s1",
  task_id: "task1",
  agent: "Claude Code",
  tool: "Agent",
  title: "Fix lint",
  status: "running",
  steps: 4,
  step: "Edit: x.py",
  started_at: minutesAgo(3),
  ended_at: "",
};

let mounted: Record<string, unknown>[] = [];

function show<P extends Record<string, unknown>>(component: Component<P, Record<string, unknown>, string>, props: P): HTMLElement {
  const target = document.createElement("div");
  document.body.append(target);
  mounted.push(mount(component, { target, props }));
  flushSync();
  return target;
}

function panel(shown: Card[], fields: { tab?: "tasks" | "files"; ontab?: () => void; onopen?: (card: Card) => void } = {}): HTMLElement {
  const none = () => {};
  const props = {
    threadId: "t",
    cards: shown,
    shown: null,
    handoff: null,
    tab: "tasks" as const,
    ontab: none,
    onopen: none,
    onclose: none,
  };
  return show(RightPanel, { ...props, ...fields });
}

const texts = (found: Iterable<Element>) => [...found].map((e) => e.textContent?.trim());

afterEach(async () => {
  await Promise.all(mounted.map((m) => unmount(m)));
  mounted = [];
  document.body.innerHTML = "";
});

describe("BackgroundButton", () => {
  it("isn't there while the conversation has nothing in the background", () => {
    expect(show(BackgroundButton, { items: [], onopen: () => {} }).querySelector("button")).toBeNull();
  });

  it("counts what runs, else what's scheduled or finished, and opens the panel", () => {
    const open = vi.fn();
    const label = (items: BackgroundItem[]) => {
      const button = show(BackgroundButton, { items, onopen: open }).querySelector("button");
      button?.click();
      return button?.textContent?.trim();
    };
    expect(label([item("a", "running"), item("b", "waiting"), item("c", "scheduled"), item("d", "failed")])).toBe("2 running");
    expect(label([item("c", "scheduled"), item("d", "done")])).toBe("1 scheduled");
    expect(label([item("d", "done"), item("e", "failed")])).toBe("2 finished");
    expect(open).toHaveBeenCalledTimes(3);
  });
});

describe("RightPanel", () => {
  it("lists everything in one place, running first, then scheduled, then ended, a compact card each", () => {
    const shown = cards(
      [
        item("v", "done", { title: "Zoo", by: "youtube", ended_at: minutesAgo(1), result: "Saved to /d/Zoo.mp4\nmore" }),
        item("c", "scheduled", { kind: "follow_up", title: "", started_at: minutesAgo(-60) }),
        item("s1", "running", { kind: "coding_task", title: "Fix the tests\nwith details", by: "Claude Code", step: "Read: y.py" }),
        item("s", "waiting", { kind: "subagent", title: "Look into it", started_at: minutesAgo(9) }),
      ],
      [fromAgent],
    );
    const list = panel(shown);
    expect(texts(list.querySelectorAll(".task"))).toEqual(["Fix lint", "Fix the tests", "Look into it", "Automatic check", "Zoo"]);
    expect(texts(list.querySelectorAll(".line"))).toEqual(["Edit: x.py", "Read: y.py", "Waiting for your answer", "Saved to /d/Zoo.mp4"]);
    expect(texts(list.querySelectorAll('[role="tab"]'))).toEqual(["Tasks", "Files"]);
    expect(list.querySelector(".status--done")?.textContent).toContain("4 min");
  });

  it("marks only a real failure as one", () => {
    const list = panel(cards([item("f", "failed", { result: "Video unavailable" }), item("x", "stopped")], []));
    expect(list.querySelectorAll(".status--failed")).toHaveLength(1);
    expect(list.querySelector(".status--failed .line")?.textContent).toBe("Video unavailable");
  });

  it("opens a card, and goes to the files", () => {
    const [onopen, ontab] = [vi.fn(), vi.fn()];
    const list = panel(cards([item("v", "running")], []), { onopen, ontab });
    list.querySelector<HTMLElement>(".card")?.click();
    expect(onopen.mock.calls[0][0].key).toBe("plugin:v");
    list.querySelectorAll<HTMLElement>('[role="tab"]')[1].click();
    expect(ontab).toHaveBeenCalledWith("files");
  });

  it("with nothing in the background, shows only the files the user asked for", () => {
    const files = panel([], { tab: "files" });
    expect(files.querySelector('[role="tab"]')).toBeNull();
    expect(files.textContent).toContain("Home folder");
  });
});

describe("a detail's tab", () => {
  it("shows beside the chat's, and closes", () => {
    const [onshow, onclose] = [vi.fn(), vi.fn()];
    const [card] = cards([item("v", "running", { title: "Zoo" })], []);
    const strip = show(DetailTabs, { cards: [card], shown: card.key, onshow, onclose });
    const tabs = [...strip.querySelectorAll<HTMLElement>('[role="tab"]')];
    expect(tabs.map((tab) => [tab.textContent?.trim(), tab.ariaSelected ?? tab.getAttribute("aria-selected")])).toEqual([
      ["Chat", "false"],
      ["Zoo", "true"],
    ]);
    tabs[0].click();
    expect(onshow).toHaveBeenCalledWith(null);
    strip.querySelector<HTMLElement>('[aria-label="Close Zoo"]')?.click();
    expect(onclose).toHaveBeenCalledWith("plugin:v");
  });

  it("says all of what a download came to, or what went wrong, and where a check's answer is", () => {
    const detail = (found: BackgroundItem) => show(WorkDetail, { card: cards([found], [])[0] });
    const result = "Downloaded Zoo\nto /d/Zoo.mp4 (12.3 MB).";
    const done = detail(item("v", "done", { result, by: "youtube" }));
    expect(done.querySelector(".result")?.textContent).toBe(result);
    expect(done.querySelector(".error-text")).toBeNull();
    expect(detail(item("v", "failed", { result: "Video unavailable" })).querySelector(".error-text")?.textContent).toBe(
      "Video unavailable",
    );
    const check = detail(item("c", "done", { kind: "follow_up", title: "the memory test" }));
    expect(check.textContent).toContain("the memory test");
    expect(check.textContent).toContain("Its answer is in the conversation.");
  });
});
