// What a conversation has in the background (core/agent/background_work.py), as its side panel lists it
// (ui/chat/background/BackgroundCards.svelte), with the subagents its coding agents sent off themselves (Claude Code's Agent tool), which that list doesn't have.
import type { AgentSubagent, BackgroundItem, TaskSession } from "$lib/api/types";
import { t } from "$lib/i18n.svelte";
import { agentDoing, agentKey } from "./subagents";

type Status = BackgroundItem["status"];
/** An agent's work is never scheduled. */
export type AgentsStatus = Exclude<Status, "scheduled">;

/** One item as its card shows it. */
export type Card = {
  key: string;
  kind: BackgroundItem["kind"];
  /** Unique among its kind: a subagent's id, a coding session's. */
  id: string;
  title: string;
  /** Its title whole, for its detail. */
  whole: string;
  status: Status;
  startedAt: string;
  endedAt: string;
  by: string;
  /** The folder a coding session works in, its full path; "" for the others. */
  folder: string;
  /** What it's doing or what came of it, in a line. */
  line: string;
  /** What came of it, or what went wrong. */
  result: string;
  /** For a coding agent's own subagent: the session its steps are in and the call that started it there. */
  within?: { sessionId: string; callId: string };
};

export function itemKey(item: Pick<BackgroundItem, "kind" | "id">): string {
  return `${item.kind}:${item.id}`;
}

/** Still at it: working, or waiting for the user's answer. */
export function working(item: { status: Status }): boolean {
  return item.status === "running" || item.status === "waiting";
}

/** A coding agent's: its session, or a subagent it sent off itself. */
export function byAgent(card: Pick<Card, "kind" | "within">): boolean {
  return card.kind === "coding_task" || card.within !== undefined;
}

/** How a conversation's coding agents are doing, in one status: waiting for the user if any is, else working if any
 * is, else how the session that ended last did. `agents` in the order of `cards`; undefined with none. */
export function agentsStatus(agents: readonly Card[]): AgentsStatus | undefined {
  const at = agents.find((c) => c.status === "waiting") ?? agents.find(working) ?? agents.find((c) => c.kind === "coding_task");
  return at?.status === "scheduled" ? undefined : at?.status;
}

export function ended(item: { status: Status }): boolean {
  return !working(item) && item.status !== "scheduled";
}

/** The cards of both, a coding session's with its folder from `sessions`, as the daemon orders its own: those at it, the newest first, those scheduled, the soonest first,
 * then those that ended, the latest first. */
export function cards(
  items: readonly BackgroundItem[],
  fromAgents: readonly AgentSubagent[],
  sessions: readonly TaskSession[] = [],
): Card[] {
  const folders = new Map(sessions.map((s) => [s.id, s.repository]));
  const all = [
    ...items.map((item) => itemCard(item, item.kind === "coding_task" ? (folders.get(item.id) ?? "") : "")),
    ...fromAgents.map(agentCard),
  ];
  const starts = (card: Card) => Date.parse(card.startedAt);
  const ends = (card: Card) => Date.parse(card.endedAt || card.startedAt);
  return [
    ...all.filter(working).sort((a, b) => starts(b) - starts(a)),
    ...all.filter((c) => c.status === "scheduled").sort((a, b) => starts(a) - starts(b)),
    ...all.filter(ended).sort((a, b) => ends(b) - ends(a)),
  ];
}

function itemCard(item: BackgroundItem, folder: string): Card {
  const whole = item.title.trim() || t("backgroundWork.check");
  return {
    key: itemKey(item),
    kind: item.kind,
    id: item.id,
    title: firstLine(whole),
    whole,
    status: item.status,
    startedAt: item.started_at,
    endedAt: item.ended_at,
    by: item.by,
    folder,
    line: itemLine(item),
    result: item.result,
  };
}

function agentCard(subagent: AgentSubagent): Card {
  return {
    key: agentKey(subagent),
    kind: "subagent",
    id: subagent.id,
    title: subagent.title,
    whole: subagent.title,
    status: subagent.status,
    startedAt: subagent.started_at,
    endedAt: subagent.ended_at,
    by: subagent.agent,
    folder: "",
    line: agentDoing(subagent) || t("subagents.steps", { count: subagent.steps }),
    result: "",
    within: { sessionId: subagent.session_id, callId: subagent.id },
  };
}

function itemLine(item: BackgroundItem): string {
  if (item.status === "waiting") return t("subagents.waitingForYou");
  if (item.status === "running") return item.step || (item.kind === "subagent" ? t("subagents.thinking") : "");
  return plain(firstLine(item.result));
}

function firstLine(text: string): string {
  return text.trim().split("\n", 1)[0];
}

/** A line of Markdown without the marks that would show in it: its heading's or quote's, bold and code. */
function plain(line: string): string {
  return line.replace(/^(?:#+|>)\s*/, "").replace(/\*\*|`/g, "");
}
