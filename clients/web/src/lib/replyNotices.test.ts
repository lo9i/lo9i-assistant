import { describe, expect, it } from "vitest";
import type { RunFinished } from "./api/types";
import { askingNotice, BODY_LENGTH, noticeWanted, notificationsBarShown, plainText, replyNotice } from "./replyNotices";

function run(change: Partial<RunFinished> = {}): RunFinished {
  return { run_id: "r1", thread_id: "t1", channel: "web", status: "ok", reply: "", opening: "Done.", ...change };
}

describe("replyNotice", () => {
  it("tells a web reply with its opening, one tag per conversation", () => {
    expect(replyNotice(run(), "Groceries")).toEqual({ title: "Groceries", body: "Done.", tag: "lo9i-reply-t1" });
  });

  it("tells runs whatever started them: other channels, follow-ups, scheduled jobs", () => {
    for (const channel of ["telegram", "cli", "worker", "voice", ""]) expect(replyNotice(run({ channel }), "x")?.body).toBe("Done.");
  });

  it("leaves out runs the user stopped", () => {
    expect(replyNotice(run({ status: "cancelled" }), "x")).toBeNull();
  });

  it("leaves a run that waits for the user to its asking notice, so it isn't told twice", () => {
    expect(replyNotice(run({ opening: "May I?", waiting: true }), "x")).toBeNull();
    expect(replyNotice(run({ opening: "" }), "x")).toBeNull();
  });

  it("cuts a long reply", () => {
    const body = replyNotice(run({ opening: "word ".repeat(100) }), "x")?.body ?? "";
    expect(body.length).toBeLessThanOrEqual(BODY_LENGTH);
    expect(body.endsWith("…")).toBe(true);
  });

  it("falls back to the reply's end from a daemon that doesn't send its opening", () => {
    expect(replyNotice(run({ opening: undefined, reply: "Hi" }), "x")?.body).toBe("Hi");
  });
});

describe("plainText", () => {
  it("strips Markdown, HTML and the choices marker", () => {
    const text = "## Plan\n\n**Push** the [branch](https://x.y) now?\n- `main` <b>ok</b> &amp; done\n<!-- choices: Yes | No -->";
    expect(plainText(text)).toBe("Plan Push the branch now? main ok & done");
  });

  it("keeps a code block's code, not its fence", () => {
    expect(plainText("```python\nprint(1)\n```")).toBe("print(1)");
  });
});

describe("notificationsBarShown", () => {
  it("shows while notifications are on and the browser hasn't decided", () => {
    expect(notificationsBarShown(true, "default")).toBe(true);
  });

  it("hides once granted or denied, when turned off, or without the API", () => {
    expect(notificationsBarShown(true, "granted")).toBe(false);
    expect(notificationsBarShown(true, "denied")).toBe(false);
    expect(notificationsBarShown(false, "default")).toBe(false);
    expect(notificationsBarShown(true, "unsupported")).toBe(false);
  });
});

describe("askingNotice", () => {
  it("says what an approval asks, with its command, under the conversation's tag", () => {
    const asked = { thread_id: "t1", interrupt_id: "i1", request: { tool: "bash", command: "rm -rf build" } };
    expect(askingNotice(asked, "Cleanup")).toEqual({ title: "Cleanup", body: "Approve bash?\nrm -rf build", tag: "lo9i-reply-t1" });
  });

  it("says a question as it's asked", () => {
    const asked = { thread_id: "t2", interrupt_id: "i2", request: { kind: "question", question: "Which one?", options: ["A", "B"] } };
    expect(askingNotice(asked, "x").body).toBe("Which one?");
  });

  it("titles a scheduled job's approval with the job, saying it's answered on a chat channel", () => {
    const asked = { thread_id: "job:x:1", interrupt_id: "i3", request: { tool: "bash", command: "ls" }, job: "cleanup", chat_only: true };
    expect(askingNotice(asked, "lo9i")).toEqual({
      title: "Job cleanup",
      body: "Approve bash?\nAnswer it on your chat channel.\nls",
      tag: "lo9i-reply-job:x:1",
    });
  });

  it("titles a device's request to run code with the device, one tag per request", () => {
    const request = { tool: "the local MCP server notes", reason: "", command: "uvx notes" };
    const asked = { thread_id: "", interrupt_id: "i4", request, device: "Laptop", chat_only: true };
    const notice = askingNotice(asked, "lo9i");
    expect([notice.title, notice.tag]).toEqual(["The device Laptop", "lo9i-asking-i4"]);
    expect(notice.body).toContain("the local MCP server notes");
  });
});

describe("noticeWanted", () => {
  it("shows every conversation's while the page is behind, the one in view included", () => {
    expect(noticeWanted("t1", true, ["t1"])).toBe(true);
    expect(noticeWanted("t2", true, [])).toBe(true);
  });

  it("shows another conversation's while the page is in front", () => {
    expect(noticeWanted("t2", false, ["t1"])).toBe(true);
    expect(noticeWanted("t2", false, [])).toBe(true);
  });

  it("doesn't show one about a conversation in view with the page in front, beside others too", () => {
    expect(noticeWanted("t1", false, ["t1"])).toBe(false);
    expect(noticeWanted("t2", false, ["t1", "t2"])).toBe(false);
  });

  it("always shows one no conversation asks", () => {
    expect(noticeWanted("", false, ["t1"])).toBe(true);
    expect(noticeWanted(null, false, [])).toBe(true);
  });
});
