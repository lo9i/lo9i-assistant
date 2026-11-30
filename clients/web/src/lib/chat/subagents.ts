// What the side panel of background subagents (ui/chat/subagents/) and the page of them all (routes/subagents) show of
// them: which work, which wait for the user and what for, the conversation each works for, and one's steps kept
// current from the `subagent_step` events that bring each as it starts and finishes.
import type { AgentSubagent, ApprovalRequest, ApprovalRequired, BackgroundStep, BackgroundSubagent, Conversation } from "$lib/api/types";
import { duration } from "$lib/duration";
import { localTime } from "$lib/health";
import { t } from "$lib/i18n.svelte";

// Its status: a background subagent's, or a coding agent's own subagent's (AgentSubagent), whose are a few of those.
type Status = BackgroundSubagent["status"];

/** One of lo9i's own or one a coding agent sent off itself (Claude Code's Agent tool), as the panel lists them. */
export type Listed = { kind: "lo9i"; key: string; subagent: BackgroundSubagent } | { kind: "agent"; key: string; subagent: AgentSubagent };

/** Still at it: working, or waiting for the user's answer. */
export function working(subagent: { status: Status }): boolean {
  return subagent.status === "running" || subagent.status === "waiting";
}

/** Both kinds together, the newest first. */
export function listed(own: BackgroundSubagent[], fromAgents: AgentSubagent[]): Listed[] {
  const all: Listed[] = [
    ...own.map((s): Listed => ({ kind: "lo9i", key: s.id, subagent: s })),
    ...fromAgents.map((s): Listed => ({ kind: "agent", key: agentKey(s), subagent: s })),
  ];
  return all.sort((a, b) => Date.parse(b.subagent.started_at) - Date.parse(a.subagent.started_at));
}

/** A coding agent's subagent's key: its call's id, which is unique only within its task. */
export function agentKey(subagent: AgentSubagent): string {
  return `agent:${subagent.thread_id}:${subagent.task_id}:${subagent.id}`;
}

/** What a coding agent's subagent's card says it's doing: its latest step while it works. */
export function agentDoing(subagent: AgentSubagent): string {
  return subagent.status === "running" ? subagent.step || t("subagents.thinking") : "";
}

/** How many of them work, and how many of those wait for the user. */
export function counts(subagents: { status: Status }[]): { working: number; waiting: number } {
  const busy = subagents.filter(working);
  return { working: busy.length, waiting: busy.filter((s) => s.status === "waiting").length };
}

/** How they're doing, in a word and a few, for the panel minimized: those waiting for the user first, then those working,
 * else how they ended (failed when any did). */
export function summary(subagents: { status: Status }[]): { status: Status; label: string } {
  const { working: busy, waiting } = counts(subagents);
  if (waiting) return { status: "waiting", label: t("subagents.waitingCount", { count: waiting }) };
  if (busy) return { status: "running", label: t("subagents.workingCount", { count: busy }) };
  const status = subagents.some((s) => s.status === "failed") ? "failed" : "done";
  return { status, label: t("subagents.endedCount", { count: subagents.length }) };
}

/** The first line of its task, what its card is named by. */
export function taskTitle(task: string): string {
  return task.trim().split("\n", 1)[0];
}

/** What it waits for, as a run's approvals are shown (ApprovalModal). */
export function asked(subagent: BackgroundSubagent): ApprovalRequired[] {
  return (subagent.waiting ?? []).map((w) => ({
    type: "ApprovalRequired",
    interrupt_id: w.interrupt_id,
    request: w.request as ApprovalRequest,
  }));
}

/** What one of those asks, in a line: an MCP tool's call as its approval is titled, anything else by its command. */
export function asks(request: ApprovalRequest): string {
  if (request.call) return t("chat.approveCall", { tool: request.call.tool, server: request.call.server });
  return String(request.command ?? request.message ?? request.reason ?? "");
}

/** Its steps with one an event brought: a new one added in its place, one that finished replacing itself. */
export function withStep(steps: BackgroundStep[], step: BackgroundStep): BackgroundStep[] {
  return [...steps.filter((s) => s.index !== step.index), step].sort((a, b) => a.index - b.index);
}

/** What its card says it's doing: what it waits for, its step in progress, or how it ended. */
export function doing(subagent: BackgroundSubagent): string {
  if (subagent.status === "waiting") return t("subagents.waitingForYou");
  if (subagent.status === "running") return subagent.step || t("subagents.thinking");
  return subagent.status === "done" ? t("subagents.answered") : subagent.result;
}

/** The title of the conversation one works for, among those listed; untitled while it has none. */
export function conversationTitle(threadId: string, conversations: Pick<Conversation, "thread_id" | "title">[]): string {
  return conversations.find((c) => c.thread_id === threadId)?.title || t("common.untitled");
}

/** When one worked, in a line: its start and, once it ended, its end (the time alone when it ended the same day) and
 * how long it took: "Sat 03 Oct 19:41 → 20:05 · 24 min". */
export function worked(startedAt: string, endedAt: string, timezone = Intl.DateTimeFormat().resolvedOptions().timeZone): string {
  const start = localTime(startedAt, timezone);
  if (!endedAt) return start;
  const end = day(startedAt, timezone) === day(endedAt, timezone) ? clockTime(endedAt, timezone) : localTime(endedAt, timezone);
  return `${start} → ${end} · ${duration(startedAt, endedAt)}`;
}

function day(timestamp: string, timezone: string): string {
  return new Intl.DateTimeFormat("en-CA", { dateStyle: "short", timeZone: timezone }).format(new Date(timestamp));
}

function clockTime(timestamp: string, timezone: string): string {
  const options = { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: timezone } as const;
  return new Intl.DateTimeFormat("en-GB", options).format(new Date(timestamp));
}
