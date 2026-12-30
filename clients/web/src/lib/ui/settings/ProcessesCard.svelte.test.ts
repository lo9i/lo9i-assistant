// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import ProcessesCard from "./ProcessesCard.svelte";

const tree = vi.hoisted(() => ({
  cpu_percent: 1,
  rss: 1024,
  processes: [
    {
      pid: 100,
      parent: null,
      depth: 0,
      kind: "daemon",
      label: "lo9i daemon",
      detail: "",
      command: "python -m lo9i.daemon --with a-very-long-argument",
      cpu_percent: 1,
      rss: 1024,
      started_at: 1,
      running_seconds: 10,
      killable: false,
    },
    {
      pid: 101,
      parent: 100,
      depth: 1,
      kind: "plugin",
      label: "weather",
      detail: "",
      command: "uv run server.py",
      cpu_percent: 0,
      rss: 1024,
      started_at: 1,
      running_seconds: 10,
      killable: true,
    },
  ],
}));
vi.mock("$lib/settingsCards.svelte", () => ({ useSettingsCards: () => ({ collapsed: () => false, waiting: false }) }));
vi.mock("$lib/daemon.svelte", () => ({
  useDaemon: () => ({ client: {}, hub: { on: () => () => {} }, notices: {} }),
  resource: () => ({ data: tree, refresh: () => {} }),
}));

let card: ReturnType<typeof mount> | null = null;
afterEach(() => {
  if (card) unmount(card);
  card = null;
  document.body.innerHTML = "";
});

function tooltip(): HTMLElement | null {
  return document.querySelector<HTMLElement>("[role=tooltip]");
}

describe("ProcessesCard's rows", () => {
  it("show what a process started once it's unfolded, with its Kill", () => {
    card = mount(ProcessesCard, { target: document.body });
    expect(document.body.textContent).not.toContain("weather");
    document.querySelector<HTMLButtonElement>("button.fold")!.click();
    flushSync();
    expect(document.body.textContent).toContain("weather");
    expect(document.body.textContent).toContain("Kill");
  });
});

describe("ProcessesCard's command tooltip", () => {
  it("shows the whole command while the row is pointed at, anywhere on it, and goes away after", () => {
    card = mount(ProcessesCard, { target: document.body });
    const row = document.querySelector<HTMLElement>(".row:not(.head)")!;
    expect(tooltip()).toBeNull();

    row.dispatchEvent(new MouseEvent("mouseenter"));
    flushSync();
    expect(tooltip()?.textContent).toBe(tree.processes[0].command);

    row.dispatchEvent(new MouseEvent("mouseleave"));
    flushSync();
    expect(tooltip()).toBeNull();
  });

  it("shows it to the keyboard when the row's name has the focus", () => {
    card = mount(ProcessesCard, { target: document.body });
    const name = document.querySelector<HTMLElement>(".name")!;
    expect(name.tabIndex).toBe(0);

    name.dispatchEvent(new FocusEvent("focus"));
    flushSync();
    expect(tooltip()?.textContent).toBe(tree.processes[0].command);
    expect(name.getAttribute("aria-describedby")).toBe(tooltip()?.id);

    name.dispatchEvent(new FocusEvent("blur"));
    flushSync();
    expect(tooltip()).toBeNull();
  });
});
