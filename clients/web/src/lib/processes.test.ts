import { describe, expect, it } from "vitest";
import type { ProcessRow } from "./api/types";
import { parents, runningFor, visible } from "./processes";

function row(pid: number, parent: number | null): ProcessRow {
  return {
    pid,
    parent,
    depth: 0,
    kind: "command",
    label: `p${pid}`,
    detail: "",
    command: "",
    cpu_percent: 0,
    rss: 0,
    started_at: 0,
    running_seconds: 0,
    killable: parent !== null,
  };
}

describe("processes", () => {
  const rows = [row(1, null), row(2, 1), row(3, 2), row(4, 1), row(9, null), row(10, 9)];

  it("folds every row under a collapsed one", () => {
    expect(visible(rows, new Set([2])).map((r) => r.pid)).toEqual([1, 2, 4, 9, 10]);
    expect(visible(rows, new Set([1])).map((r) => r.pid)).toEqual([1, 9, 10]);
    expect(visible(rows, new Set()).length).toBe(rows.length);
  });

  it("knows which rows have others under them", () => {
    expect([...parents(rows)].sort()).toEqual([1, 2, 9]);
  });

  it("says how long a process has run", () => {
    expect(runningFor(5)).toBe("5 s");
    expect(runningFor(125 * 60)).toBe("2 h 5 min");
  });
});
