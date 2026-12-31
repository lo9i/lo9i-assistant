// What a run waits for, in a line: the title of the dialog that asks it (ui/chat/ApprovalModal.svelte), which the card
// of one the user hid shows too (ui/chat/PendingAsk.svelte).
import type { ApprovalRequest } from "$lib/api/types";
import { t, type Key } from "$lib/i18n.svelte";
import { pluginLabel } from "$lib/plugins";

export function askTitle(request: ApprovalRequest): string {
  const name = pluginLabel(request.name ?? request.server?.name ?? request.skill?.name ?? "");
  switch (request.kind) {
    case "question":
      return request.question ?? t("chat.pickOne");
    case "form":
      return t("form.asks", { server: request.asked_by ?? "" });
    case "plugin":
      return t("install.title", { name });
    case "plugin_setup":
      return t("chat.setUp", { name });
    default:
      return approvalTitle(request);
  }
}

// The actions and labels of a call's summary (core/tools/summary.py) the app has words for.
const ACTIONS: Record<string, Key> = {
  start_task: "approval.action.start_task",
  stop_task: "approval.action.stop_task",
  restart_daemon: "approval.action.restart_daemon",
  bash: "approval.action.bash",
  send_email: "approval.action.send_email",
  send_message: "approval.action.send_message",
  save_skill: "approval.action.save_skill",
  delete_skill: "approval.action.delete_skill",
  import_skills: "approval.action.import_skills",
  sampling: "approval.action.sampling",
  remember: "approval.action.remember",
  forget: "approval.action.forget",
  update_profile: "approval.action.update_profile",
  tool: "approval.action.tool",
};
// What an action does, for one whose title doesn't say it all.
const ABOUT: Record<string, Key> = {
  restart_daemon: "approval.about.restart_daemon",
};
const LABELS: Record<string, Key> = {
  where: "approval.label.where",
  title: "approval.label.title",
  what: "approval.label.what",
  continues: "approval.label.continues",
  task: "approval.label.task",
  command: "approval.label.command",
  from: "approval.label.from",
  to: "approval.label.to",
  subject: "approval.label.subject",
  message: "approval.label.message",
  attachments: "approval.label.attachments",
  description: "approval.label.description",
  skills: "approval.label.skills",
  text: "approval.label.text",
  fact: "approval.label.fact",
  items: "approval.label.items",
};

/** An approval's: an MCP tool's call by its tool and server (core/mcp/described.py), any other call by what it does
 *  (core/tools/summary.py), else the tool asking. */
export function approvalTitle(request: ApprovalRequest): string {
  if (request.call) return t("chat.approveCall", { tool: request.call.tool, server: request.call.server });
  if (request.summary) {
    const action = Object.hasOwn(ACTIONS, request.summary.action) ? ACTIONS[request.summary.action] : ACTIONS.tool;
    return t(action, { subject: request.summary.subject });
  }
  return request.tool ? t("chat.approveTool", { tool: String(request.tool) }) : t("chat.approveAction");
}

/** What a summary's action does, when its title doesn't say it all. */
export function approvalAbout(request: ApprovalRequest): string | undefined {
  const action = request.summary?.action;
  return action && Object.hasOwn(ABOUT, action) ? t(ABOUT[action]) : undefined;
}

/** A summary line's label in words: one the app translates, else the argument's name ("follow_up_of" as "Follow up
 *  of"). */
export function summaryLabel(line: { label?: string; name?: string }): string {
  if (line.label && Object.hasOwn(LABELS, line.label)) return t(LABELS[line.label]);
  const name = (line.name ?? line.label ?? "").replaceAll("_", " ");
  return name.charAt(0).toUpperCase() + name.slice(1);
}

/** A command in three: the part that made lo9i ask, and what's before and after it. Python counts its places in code
 *  points, a string here in UTF-16 units. */
export function aroundMatched(command: string, matched: { start: number; end: number }): [string, string, string] {
  const characters = Array.from(command);
  const between = (from: number, to?: number) => characters.slice(from, to).join("");
  return [between(0, matched.start), between(matched.start, matched.end), between(matched.end)];
}
