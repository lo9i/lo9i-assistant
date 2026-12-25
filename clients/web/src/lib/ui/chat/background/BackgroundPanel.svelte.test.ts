// @vitest-environment jsdom
import { flushSync, mount, unmount, type Component } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BackgroundItem } from "$lib/api/types";
import BackgroundButton from "./BackgroundButton.svelte";
import BackgroundPanel from "./BackgroundPanel.svelte";

function item(id: string, status: BackgroundItem["status"], fields: Partial<BackgroundItem> = {}): BackgroundItem {
  const started_at = new Date(Date.now() - 5 * 60_000).toISOString();
  return { id, kind: "plugin", title: id, status, started_at, ended_at: "", by: "", step: "", result: "", ...fields };
}

let mounted: Record<string, unknown>[] = [];

function show<P extends Record<string, unknown>>(component: Component<P>, props: P): HTMLElement {
  const target = document.createElement("div");
  document.body.append(target);
  mounted.push(mount(component, { target, props }));
  flushSync();
  return target;
}

const button = (items: BackgroundItem[], ontoggle = () => {}) =>
  show(BackgroundButton, { items, open: false, ontoggle }).querySelector("button");
const cards = (items: BackgroundItem[]) => [...show(BackgroundPanel, { items, onclose: () => {} }).querySelectorAll("li")];

afterEach(async () => {
  await Promise.all(mounted.map((m) => unmount(m)));
  mounted = [];
  document.body.innerHTML = "";
});

describe("BackgroundButton", () => {
  it("isn't there while the conversation has nothing in the background", () => {
    expect(button([])).toBeNull();
  });

  it("counts what runs, one waiting for the user included, not what's scheduled or ended, and opens the panel", () => {
    const toggle = vi.fn();
    const shown = button([item("a", "running"), item("b", "waiting"), item("c", "scheduled"), item("d", "failed")], toggle);
    expect(shown?.textContent?.trim()).toBe("2 running");
    shown?.click();
    expect(toggle).toHaveBeenCalledOnce();
  });

  it("says what's scheduled, or finished, once nothing runs", () => {
    expect(button([item("c", "scheduled"), item("d", "done")])?.textContent?.trim()).toBe("1 scheduled");
    expect(button([item("d", "done"), item("e", "failed")])?.textContent?.trim()).toBe("2 finished");
  });
});

describe("BackgroundPanel", () => {
  it("shows a download by its title while it runs, then its file and size", () => {
    const [running] = cards([item("v", "running", { title: "Zoo", by: "youtube" })]);
    expect(running.querySelector(".task")?.textContent).toBe("Zoo");
    expect(running.querySelector(".kind")?.textContent).toContain("youtube");
    expect(running.textContent).toContain("5 min");
    const result = "Downloaded Zoo to /d/Zoo.mp4 (12.3 MB).";
    const [done] = cards([item("v", "done", { ended_at: new Date().toISOString(), result })]);
    expect(done.querySelector(".result")?.textContent).toBe(result);
  });

  it("shows a coding task's agent and step, and folds a subagent's answer", () => {
    const [task, subagent] = cards([
      item("t", "running", { kind: "coding_task", title: "Fix the tests", by: "Claude Code", step: "Edit: x.py" }),
      item("s", "done", { kind: "subagent", title: "Look into it\nwith details", result: "**Found** it." }),
    ]);
    expect(task.querySelector(".kind")?.textContent).toContain("Claude Code");
    expect(task.querySelector(".doing")?.textContent).toBe("Edit: x.py");
    expect(subagent.querySelector(".task")?.textContent).toBe("Look into it");
    expect(subagent.querySelector("details strong")?.textContent).toBe("Found");
  });

  it("says when a check runs and what it's for, and only a failed item is marked as an error", () => {
    const [check, unnamed, failed] = cards([
      item("c", "scheduled", { kind: "follow_up", title: "the memory test" }),
      item("u", "scheduled", { kind: "follow_up", title: "" }),
      item("f", "failed", { result: "Video unavailable" }),
    ]);
    expect(check.querySelector(".status")?.textContent).toMatch(/^Scheduled for .*\d\d:\d\d$/);
    expect(check.querySelector(".task")?.textContent).toBe("the memory test");
    expect(unnamed.querySelector(".task")?.textContent).toBe("Automatic check");
    expect(failed.querySelector(".result")?.textContent).toBe("Video unavailable");
    expect([check, unnamed, failed].map((c) => c.classList.contains("status--failed"))).toEqual([false, false, true]);
  });
});
