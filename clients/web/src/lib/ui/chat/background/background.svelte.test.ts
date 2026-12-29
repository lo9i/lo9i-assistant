// @vitest-environment jsdom
import { flushSync, mount, unmount, type Component } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AgentSubagent, BackgroundItem, TaskSession } from "$lib/api/types";
import { cards, type Card } from "$lib/chat/backgroundWork";
import type { SideTab } from "$lib/sidePanel.svelte";
import { sidePanel } from "$lib/sidebar.svelte";
import DetailTabs from "../DetailTabs.svelte";
import RightPanel from "../RightPanel.svelte";
import WorkDetail from "./WorkDetail.svelte";

const { tasks, subagents } = vi.hoisted(() => ({
  tasks: { stop: vi.fn(async () => {}), remove: vi.fn(async () => {}) },
  subagents: { stop: vi.fn(async () => {}), remove: vi.fn(async () => {}) },
}));

vi.mock("$lib/daemon.svelte", async (actual) => ({
  ...(await actual<typeof import("$lib/daemon.svelte")>()),
  useDaemon: () => ({
    client: {
      tasks,
      subagents,
      folders: { home: () => ({ contents: async () => ({ root: "/home/me", entries: [], truncated: false }) }) },
    },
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

function panel(
  shown: Card[],
  fields: {
    tab?: SideTab;
    loading?: boolean;
    stacked?: boolean;
    ontab?: () => void;
    onopen?: (card: Card) => void;
    onremoved?: (card: Card) => void;
  } = {},
): HTMLElement {
  const none = () => {};
  const props = {
    threadId: "t",
    cards: shown,
    shown: null,
    handoff: null,
    tab: "tasks" as const,
    ontab: none,
    onopen: none,
    onfile: none,
    onremoved: none,
  };
  return show(RightPanel, { ...props, ...fields });
}

const names = (side: HTMLElement) =>
  [...side.querySelectorAll("header button")].map((b) => b.getAttribute("aria-label") ?? b.textContent?.trim());
const texts = (found: Iterable<Element>) => [...found].map((e) => e.textContent?.trim());

afterEach(async () => {
  await Promise.all(mounted.map((m) => unmount(m)));
  mounted = [];
  if (sidePanel.collapsed) sidePanel.toggle();
  document.body.innerHTML = "";
});

describe("RightPanel", () => {
  it("lists the coding agents' work in Agents and the rest in Tasks, running first, then scheduled, then ended, a compact card each", () => {
    const shown = cards(
      [
        item("v", "done", { title: "Zoo", by: "youtube", ended_at: minutesAgo(1), result: "Saved to /d/Zoo.mp4\nmore" }),
        item("c", "scheduled", { kind: "follow_up", title: "", started_at: minutesAgo(-60) }),
        item("s1", "running", { kind: "coding_task", title: "Fix the tests\nwith details", by: "Claude Code", step: "Read: y.py" }),
        item("s", "waiting", { kind: "subagent", title: "Look into it", started_at: minutesAgo(9) }),
      ],
      [fromAgent],
    );
    const agents = panel(shown, { tab: "agents" });
    expect(texts(agents.querySelectorAll(".task"))).toEqual(["Fix lint", "Fix the tests"]);
    expect(texts(agents.querySelectorAll(".line"))).toEqual(["Edit: x.py", "Read: y.py"]);
    const list = panel(shown);
    expect(texts(list.querySelectorAll(".task"))).toEqual(["Look into it", "Automatic check", "Zoo"]);
    expect(texts(list.querySelectorAll(".line"))).toEqual(["Waiting for your answer", "Saved to /d/Zoo.mp4"]);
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
    list.querySelector<HTMLElement>(".task")?.click();
    expect(onopen.mock.calls[0][0].key).toBe("plugin:v");
    list.querySelectorAll<HTMLElement>('[role="tab"]')[2].click();
    expect(ontab).toHaveBeenCalledWith("files");
  });

  it("says a coding session's agent and folder, its whole path on hover", () => {
    const session = { id: "s1", repository: "/Users/me/src/app" } as TaskSession;
    const list = panel(cards([item("s1", "running", { kind: "coding_task", by: "Claude Code" })], [], [session]), { tab: "agents" });
    expect(list.querySelector(".by")?.textContent?.trim()).toBe("Claude Code · app");
    expect(list.querySelector<HTMLElement>(".task")?.title).toContain("/Users/me/src/app");
  });

  it("stops one at work once confirmed, without opening it", () => {
    const onopen = vi.fn();
    const list = panel(cards([item("s1", "running", { kind: "coding_task", by: "Claude Code" })], []), { tab: "agents", onopen });
    const press = (label: string, within: ParentNode) =>
      [...within.querySelectorAll("button")].findLast((b) => b.textContent?.trim() === label)?.click();
    press("Stop", list);
    flushSync();
    expect(document.body.textContent).toContain("Stop Claude Code?");
    expect(tasks.stop).not.toHaveBeenCalled();
    press("Stop", document.body);
    expect(tasks.stop).toHaveBeenCalledWith("t", "s1");
    expect(onopen).not.toHaveBeenCalled();
  });

  it("removes one that ended, and offers neither for what lo9i can't stop", async () => {
    const onremoved = vi.fn();
    const ended = panel(cards([item("s", "done", { kind: "subagent" })], []), { onremoved });
    const remove = ended.querySelector<HTMLElement>(".head .btn");
    expect(remove?.textContent?.trim()).toBe("Remove");
    remove?.click();
    await vi.waitFor(() => expect(onremoved).toHaveBeenCalledOnce());
    expect(subagents.remove).toHaveBeenCalledWith("s");
    for (const tab of ["agents", "tasks"] as const) {
      const side = panel(cards([item("v", "running")], [fromAgent]), { tab });
      expect(side.querySelectorAll(".task")).toHaveLength(1);
      expect(side.querySelector(".head .btn")).toBeNull();
    }
  });

  it("has its collapse button beside its tabs, on either, and its divider", () => {
    const shown = cards([item("v", "running")], []);
    for (const tab of ["agents", "tasks", "files", "attachments", "context"] as const) {
      const side = panel(shown, { tab });
      expect(names(side)).toEqual(["Collapse the panel", "Agents", "Tasks", "Files", "Attachments", "Context"]);
      expect(side.querySelector('[role="separator"]')).not.toBeNull();
    }
    expect(panel(shown, { tab: "files" }).textContent).toContain("Home folder");
  });

  it("sits above the chat where there's no room beside it, with no divider", () => {
    const side = panel(cards([item("v", "running")], []), { stacked: true });
    expect(side.querySelector("aside")?.classList.contains("stacked")).toBe(true);
    expect(side.querySelector('[role="separator"]')).toBeNull();
  });

  it.each([false, true])("collapses to a strip that still shows, and expands again (above the chat: %s)", (stacked) => {
    const side = panel(cards([item("v", "running"), item("d", "done")], []), { stacked });
    const press = (label: string) => {
      side.querySelector<HTMLElement>(`header [aria-label="${label}"]`)?.click();
      flushSync();
    };
    press("Collapse the panel");
    expect(side.querySelector("aside.strip")).not.toBeNull();
    expect(names(side)).toEqual(["Agents", "Tasks", "Files", "Attachments", "Context"]);
    expect(side.querySelector(".count")?.textContent).toBe("1");
    expect(side.querySelector('.task, [role="separator"], [role="tab"]')).toBeNull();
    press("Tasks");
    expect(side.querySelector("aside.strip")).toBeNull();
    expect(texts(side.querySelectorAll(".task"))).toEqual(["v", "d"]);
  });

  it("shows with no tasks too, saying so once they're read", () => {
    const side = panel([]);
    expect(names(side)).toEqual(["Collapse the panel", "Agents", "Tasks", "Files", "Attachments", "Context"]);
    expect(side.textContent).toContain("No tasks yet");
    expect(panel([], { tab: "agents" }).textContent).toContain("No agents yet");
    expect(panel([], { loading: true }).textContent).not.toContain("No tasks yet");
  });

  it("shows the conversation's context in its tab", () => {
    const side = panel([], { tab: "context" });
    expect(side.querySelector('[role="region"][aria-label="Conversation context"]')).not.toBeNull();
    expect(side.textContent).not.toContain("No tasks yet");
  });

  it("counts each tab's own at work on its icon", () => {
    const side = panel(cards([item("v", "running"), item("c", "scheduled", { kind: "follow_up" })], [fromAgent]));
    const counts = (icons: string) =>
      [...side.querySelectorAll(icons)].map((b) => b.querySelector("svg") && (b.querySelector(".count")?.textContent ?? ""));
    expect(counts('[role="tab"]')).toEqual(["1", "1", "", "", ""]);
    sidePanel.toggle();
    flushSync();
    expect(counts(".icon")).toEqual(["1", "1", "", "", ""]);
  });

  it("pulses the agents' icon while one works, whichever tab shows, open or collapsed, its name saying how they're doing", () => {
    const session = (id: string, status: BackgroundItem["status"]) => item(id, status, { kind: "coding_task" });
    const agents = (items: BackgroundItem[]) => {
      const side = panel(cards(items, []));
      expect(side.querySelector("header .mark")).toBeNull();
      return [names(side).find((name) => name?.startsWith("Agents")), side.querySelectorAll("header .pulsing").length];
    };
    const each = () => {
      expect(agents([session("a", "failed"), session("b", "running")])).toEqual(["Agents · Working", 1]);
      expect(agents([session("a", "running"), session("b", "waiting")])).toEqual(["Agents · Waiting for you", 1]);
      expect(agents([session("a", "waiting")])).toEqual(["Agents · Waiting for you", 0]);
      expect(agents([session("a", "done")])).toEqual(["Agents · Done", 0]);
      expect(agents([session("a", "failed")])).toEqual(["Agents · Failed", 0]);
      expect(agents([item("v", "running")])).toEqual(["Agents", 0]);
    };
    each();
    sidePanel.toggle();
    flushSync();
    each();
  });

  it.each([
    ["Agents", "agents"],
    ["Tasks", "tasks"],
    ["Files", "files"],
    ["Attachments", "attachments"],
    ["Context", "context"],
  ])("expands on the tab whose icon is pressed: %s", (label, tab) => {
    sidePanel.toggle();
    const ontab = vi.fn();
    const side = panel(cards([item("v", "running")], []), { ontab });
    side.querySelector<HTMLElement>(`header [aria-label="${label}"]`)?.click();
    expect(ontab).toHaveBeenCalledWith(tab);
    expect(sidePanel.collapsed).toBe(false);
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
    expect(tabs[1].firstElementChild?.classList.contains("mark--running")).toBe(true);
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
