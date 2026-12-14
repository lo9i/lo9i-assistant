// lo9i's processes (src/lo9i/core/processes/), for Settings → System's Processes: the tree's rows, how long each has
// run, and which rows a collapsed one hides.
import type { ProcessRow } from "./api/types";
import { duration } from "./duration";
import { formatNumber, t, type Key } from "./i18n.svelte";

/** How long it has run, as the app says durations elsewhere ("12 min", "2 h 5 min"), under a minute in seconds. */
export function runningFor(seconds: number): string {
  if (seconds < 60) return t("processes.seconds", { seconds });
  return duration(new Date(0).toISOString(), new Date(seconds * 1000).toISOString());
}

/** CPU as top shows it: percent of one core, over 100 on several. */
export function cpu(percent: number): string {
  return `${formatNumber(percent, { maximumFractionDigits: percent < 10 ? 1 : 0 })}%`;
}

/** The rows shown with those in `collapsed` folded: every row under a folded one is left out. The rows come in the
 * tree's order, each after its parent. */
export function visible(rows: ProcessRow[], collapsed: ReadonlySet<number>): ProcessRow[] {
  const hidden = new Set<number>();
  return rows.filter((row) => {
    if (row.parent !== null && (hidden.has(row.parent) || collapsed.has(row.parent))) {
      hidden.add(row.pid);
      return false;
    }
    return true;
  });
}

/** The pids that have rows under them, which can be folded. */
export function parents(rows: ProcessRow[]): Set<number> {
  return new Set(rows.flatMap((row) => (row.parent === null ? [] : [row.parent])));
}

const KINDS: Record<ProcessRow["kind"], Key> = {
  daemon: "processes.kinds.daemon",
  agent: "processes.kinds.agent",
  plugin: "processes.kinds.plugin",
  browser: "processes.kinds.browser",
  command: "processes.kinds.command",
};

/** What kind of process lo9i knows it is: the daemon, a coding agent's worker, a plugin's, the pages' browser. */
export function kindName(kind: ProcessRow["kind"]): string {
  return t(KINDS[kind]);
}
