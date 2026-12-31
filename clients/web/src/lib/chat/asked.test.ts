import { describe, expect, it } from "vitest";
import { aroundMatched, askTitle, summaryLabel } from "./asked";

describe("askTitle", () => {
  it("names each kind of ask as its dialog is titled", () => {
    expect(askTitle({ kind: "question", question: "Which one?" })).toBe("Which one?");
    expect(askTitle({ kind: "question" })).toBe("Pick one");
    expect(askTitle({ kind: "form", asked_by: "billing" })).toBe("billing asks");
    expect(askTitle({ kind: "plugin", name: "telegram" })).toBe("Install Telegram");
    expect(askTitle({ kind: "plugin_setup", name: "gmail" })).toBe("Set up Gmail");
    expect(askTitle({ tool: "bash" })).toBe("Approve bash?");
    expect(askTitle({})).toBe("Approve this action?");
  });

  it("names an MCP tool's call by its tool and server", () => {
    const call = { server: "billing", tool: "setup", does: "", arguments: [], why: "untrusted" as const };
    expect(askTitle({ tool: "mcp__billing__setup", call })).toBe("Approve setup from billing?");
  });
});

describe("a call in plain words", () => {
  it("is titled by what it does, an unknown action as the tool it uses", () => {
    const summary = (action: string, subject = "") => ({ tool: "x", summary: { action, subject, lines: [] } });
    expect(askTitle(summary("bash"))).toBe("Run a command on this computer?");
    expect(askTitle(summary("start_task", "Claude Code"))).toBe("Start a Claude Code task?");
    expect(askTitle(summary("tool", "schedule job"))).toBe("Use schedule job?");
    expect(askTitle(summary("something_new", "thing"))).toBe("Use thing?");
  });

  it("labels its lines in words, an argument by its name", () => {
    expect(summaryLabel({ label: "where" })).toBe("Where");
    expect(summaryLabel({ name: "follow_up_of" })).toBe("Follow up of");
  });
});

describe("aroundMatched", () => {
  it("splits a command at places counted in code points", () => {
    expect(aroundMatched("echo 🙂; sudo ls", { start: 8, end: 12 })).toEqual(["echo 🙂; ", "sudo", " ls"]);
  });
});
