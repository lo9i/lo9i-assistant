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
  ],
}));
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

describe("ProcessesCard's command tooltip", () => {
  it("shows the whole command while the name is pointed at or focused, and goes away after", () => {
    card = mount(ProcessesCard, { target: document.body });
    const name = document.querySelector<HTMLElement>(".name")!;
    expect(tooltip()).toBeNull();

    name.dispatchEvent(new MouseEvent("mouseenter"));
    flushSync();
    expect(tooltip()?.textContent).toBe(tree.processes[0].command);
    expect(name.getAttribute("aria-describedby")).toBe(tooltip()?.id);

    name.dispatchEvent(new MouseEvent("mouseleave"));
    flushSync();
    expect(tooltip()).toBeNull();

    name.dispatchEvent(new FocusEvent("focus"));
    flushSync();
    expect(tooltip()?.textContent).toBe(tree.processes[0].command);
    name.dispatchEvent(new FocusEvent("blur"));
    flushSync();
    expect(tooltip()).toBeNull();
  });
});
