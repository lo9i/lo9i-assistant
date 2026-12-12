import { describe, expect, it } from "vitest";
import type { RunFinished } from "./api/types";
import { BODY_LENGTH, notificationsBarShown, plainText, replyNotice } from "./replyNotices";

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

  it("tells a run that waits for the user even without words", () => {
    expect(replyNotice(run({ opening: "", waiting: true }), "x")?.body).toBe("Waiting for your answer");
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
