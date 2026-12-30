import { render } from "svelte/server";
import { describe, expect, it, vi } from "vitest";
import ProcessesCard from "./ProcessesCard.svelte";

const row = {
  depth: 0,
  detail: "",
  cpu_percent: 0.5,
  rss: 50 * 1024 * 1024,
  started_at: 1,
  running_seconds: 3600,
};

const tree = {
  cpu_percent: 12.5,
  rss: 300 * 1024 * 1024,
  processes: [
    { ...row, pid: 100, parent: null, kind: "daemon", label: "lo9i daemon", command: "python -m lo9i.daemon", killable: false },
    { ...row, pid: 101, parent: 100, depth: 1, kind: "plugin", label: "weather", command: "uv run server.py", killable: true },
    {
      ...row,
      pid: 200,
      parent: null,
      kind: "agent",
      label: "Claude Code",
      detail: "t1 · Fix the tests",
      command: "node worker.js /tasks/t1",
      killable: true,
    },
  ],
};

vi.mock("$lib/settingsCards.svelte", () => ({ useSettingsCards: () => ({ collapsed: () => false, waiting: false }) }));
vi.mock("$lib/daemon.svelte", () => ({
  useDaemon: () => ({ client: {}, hub: { on: () => () => {} }, notices: {} }),
  resource: () => ({ data: tree }),
}));

describe("ProcessesCard", () => {
  it("lists the daemon and the coding agents with what lo9i knows of each, what they started folded", () => {
    const { body } = render(ProcessesCard);
    expect(body).toContain('aria-label="Show what it started"');
    expect(body).not.toContain("weather");
    for (const text of ["lo9i daemon", "Claude Code", "coding agent", "t1 · Fix the tests", "1 h"]) {
      expect(body).toContain(text);
    }
    expect(body).toContain("3 processes");
  });

  it("has no command column: a command shows only when its name is pointed at", () => {
    const { body } = render(ProcessesCard);
    expect(body).not.toContain("uv run server.py");
    expect(body).not.toContain(">Command<");
  });

  it("offers Kill on every row shown but the daemon's, without asking yet", () => {
    const { body } = render(ProcessesCard);
    expect(body.match(/>Kill</g)?.length).toBe(1);
    expect(body).not.toContain("Kill it?");
    expect(body).not.toContain("btn--danger");
  });
});
