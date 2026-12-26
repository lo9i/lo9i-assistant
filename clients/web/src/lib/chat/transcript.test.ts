import { describe, expect, it } from "vitest";
import type { RunEvent, ShownMessage } from "../api/types";
import {
  addBrief,
  addCarried,
  addNotice,
  addUser,
  apply,
  denied,
  empty,
  endRun,
  fromHistory,
  inlineArg,
  pinnable,
  showedHeld,
  toolRunning,
  withWhole,
} from "./transcript";

const play = (events: RunEvent[]) => events.reduce(apply, addUser(empty, "hi", []));
const kinds = (events: RunEvent[]) => play(events).items.map((item) => item.kind);

describe("transcript", () => {
  it("marks the call or the step whose approval the user rejected as denied", () => {
    const t = play([
      { type: "ToolStarted", name: "delegate", args: { task: "clean" }, id: "d1" },
      { type: "ToolStarted", name: "bash", args: { command: "rm -rf build" }, id: "s1", within: "d1" },
    ]);
    const [, call] = denied(t, "s1").items;
    expect(call).toMatchObject({ kind: "tool", callId: "d1", steps: [{ callId: "s1", denied: true }] });
    expect(denied(t, "d1").items[1]).toMatchObject({ callId: "d1", denied: true });
  });

  it("keeps a call from history that the user rejected as denied", () => {
    const [call] = fromHistory([
      {
        role: "tool",
        text: "bash",
        detail: "git push",
        output: "The user rejected this (no).",
        call_id: "c1",
        partial: false,
        denied: true,
        dispatch_id: "",
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        voice: "",
        at: "",
        message_id: "",
      } as ShownMessage,
    ]).items;
    expect(call).toMatchObject({ kind: "tool", callId: "c1", denied: true });
  });

  it("shows a quick exchange carried from the inbox before the message that followed it up", () => {
    const t = fromHistory([
      {
        role: "carried",
        text: "**You:** how far?",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
      {
        role: "user",
        text: "plan the drive",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
    ]);
    expect(t.items.map((i) => i.kind)).toEqual(["carried", "user"]);
    const followed = fromHistory([
      {
        role: "notice",
        text: "⚠️ convert: it failed",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
    ]);
    expect(followed.items[0]).toMatchObject({ kind: "notice", text: "⚠️ convert: it failed" });
    expect(addCarried(empty, "**You:** how far?").items[0]).toMatchObject({ kind: "carried", text: "**You:** how far?" });
    // A follow-up run started elsewhere shows what it follows up on as it starts, as history does.
    expect(addNotice(empty, "⚠️ convert: it failed").items[0]).toMatchObject({ kind: "notice", text: "⚠️ convert: it failed" });
  });

  it("shows a change of the conversation's model where it was made, naming the model", () => {
    const t = fromHistory([
      {
        role: "model",
        text: "Fast One",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
    ]);
    expect(t.items[0]).toMatchObject({ kind: "model", name: "Fast One" });
  });

  it("marks what waits for an update to install as it was marked when it was sent", () => {
    const t = fromHistory([
      {
        role: "user",
        text: "earlier",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
      {
        role: "user",
        text: "still there?",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "h1",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
    ]);
    expect(t.items.map((i) => i.kind)).toEqual(["user", "user", "held"]);
    expect(t.items[2]).toMatchObject({ kind: "held", heldId: "h1" });
    expect(showedHeld(t, "h1")).toBe(true);
  });

  it("shows a task the assistant wrote for its agent as its brief, never as the user's message, and pins only theirs", () => {
    const t = fromHistory([
      {
        role: "user",
        text: "fix the tests with claude",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
      {
        role: "brief",
        text: "Fix the failing tests",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "Claude Code",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
    ]);
    expect(t.items[1]).toEqual({ kind: "brief", id: 2, text: "Fix the failing tests", agent: "Claude Code" });
    // A run that sends one, followed from its start, shows it as history does.
    expect(addBrief(empty, "Fix the failing tests", "Claude Code").items[0]).toMatchObject({ kind: "brief", agent: "Claude Code" });
    expect(t.items.filter(pinnable).map((i) => i.text)).toEqual(["fix the tests with claude"]);
  });

  it("shows a run that failed with the error it ended with, as it showed live", () => {
    const t = fromHistory([
      {
        role: "user",
        text: "remember my goal",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
      {
        role: "error",
        text: "OperationalError: database is locked",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
    ]);
    expect(t.items[1]).toMatchObject({ kind: "error", message: "OperationalError: database is locked" });
  });

  it("streams text into one message until another event arrives", () => {
    const t = play([
      { type: "TextDelta", text: "Hel" },
      { type: "TextDelta", text: "lo" },
      { type: "ToolStarted", name: "bash", args: { command: "ls" } },
      { type: "TextDelta", text: "Done" },
    ]);
    expect(t.items.map((i) => (i.kind === "assistant" ? i.text : i.kind))).toEqual(["user", "Hello", "tool", "Done"]);
  });

  it("shows a message sent to a working agent among its steps, and its words after it as a new message", () => {
    const t = play([
      { type: "TextDelta", text: "Running the tests" },
      { type: "ToolStarted", name: "Bash", args: { detail: "pytest" } },
      { type: "UserSaid", text: "skip the slow ones", files: ["slow.txt"] },
      { type: "TextDelta", text: "Skipping them" },
    ]);
    expect(t.items.map((i) => (i.kind === "assistant" || i.kind === "user" ? i.text : i.kind))).toEqual([
      "hi",
      "Running the tests",
      "tool",
      "skip the slow ones",
      "Skipping them",
    ]);
    expect(t.items.find((i) => i.kind === "user" && i.text === "skip the slow ones")).toMatchObject({ files: ["slow.txt"] });
  });

  it("keeps a message the agent gets to later out of the chat, in the queue, until it takes it", () => {
    const t = play([
      { type: "UserSaid", text: "look at the docs", id: "m1", waiting: true },
      { type: "UserSaid", text: "skip the slow ones", files: ["slow.txt"], id: "m2", waiting: true },
      { type: "ToolStarted", name: "Bash", args: {} },
      { type: "UserTaken", id: "m1" },
    ]);
    const users = (items: typeof t.items) => items.flatMap((i) => (i.kind === "user" ? [i.text] : []));
    expect(users(t.items)).toEqual(["hi", "look at the docs"]); // where the agent took it: after the call
    expect(t.items.at(-1)).toMatchObject({ kind: "user", text: "look at the docs" });
    expect(t.waiting).toEqual([{ messageId: "m2", text: "skip the slow ones", files: ["slow.txt"] }]);
  });

  it("drops a message taken back from the queue, and the whole queue once the run stops or ends", () => {
    const t = play([
      { type: "UserSaid", text: "look at the docs", id: "m1", waiting: true },
      { type: "UserSaid", text: "skip the slow ones", id: "m2", waiting: true },
      { type: "UserWithdrawn", id: "m1" },
    ]);
    expect(t.waiting.map((w) => w.messageId)).toEqual(["m2"]);
    expect(apply(t, { type: "UserTaken", id: "m1" }).items).toEqual(t.items); // gone: nothing to show
    expect(apply(t, { type: "Cancelled" }).waiting).toEqual([]);
    expect(apply(t, { type: "Error", message: "it broke" }).waiting).toEqual([]);
    expect(endRun(t).waiting).toEqual([]);
  });

  it("shows the messages the agent never got to, and those sent again, as history kept them", () => {
    const shown = {
      detail: "",
      output: "",
      dispatch_id: "",
      call_id: "",
      partial: false,
      agent: "",
      held: "",
      voice: "",
      message_id: "",
      at: "",
    };
    const t = fromHistory([
      { role: "user", text: "skip the slow ones", ...shown, untaken: true, resent: false, denied: false },
      { role: "user", text: "skip the slow ones", ...shown, untaken: false, resent: true, denied: false },
    ]);
    expect(t.items.map((i) => i.kind === "user" && i.note)).toEqual(["resent"]);
    expect(addUser(empty, "skip the slow ones", [], undefined, "resent").items[0]).toMatchObject({ note: "resent" });
  });

  it("keeps when a tool call started, live and from history", () => {
    const live = play([{ type: "ToolStarted", name: "bash", args: {}, at: "2026-11-04T09:30:00+00:00" }]);
    expect(live.items.at(-1)).toMatchObject({ kind: "tool", at: "2026-11-04T09:30:00+00:00" });
    const shown = {
      detail: "ls",
      output: "",
      dispatch_id: "",
      call_id: "c1",
      partial: false,
      agent: "",
      held: "",
      voice: "",
      message_id: "",
    };
    const t = fromHistory([
      { role: "tool", text: "bash", ...shown, untaken: false, resent: false, denied: false, at: "2026-11-04T09:30:00+00:00" },
    ]);
    expect(t.items[0]).toMatchObject({ kind: "tool", at: "2026-11-04T09:30:00+00:00" });
    const before = fromHistory([{ role: "tool", text: "bash", ...shown, untaken: false, resent: false, denied: false, at: "" }]);
    expect(before.items[0]).not.toHaveProperty("at");
  });

  it("matches tool results to calls in order", () => {
    const t = play([
      { type: "ToolStarted", name: "bash", args: {} },
      { type: "ToolStarted", name: "bash", args: {} },
      { type: "ToolFinished", name: "bash", output: "first" },
    ]);
    const tools = t.items.filter((i) => i.kind === "tool");
    expect(tools.map((i) => [i.state, i.output])).toEqual([
      ["done", "first"],
      ["running", undefined],
    ]);
  });

  it("knows while a tool call runs, so the chat shows its card and not Thinking too", () => {
    expect(toolRunning(play([{ type: "ToolStarted", name: "Claude Code", args: {} }]))).toBe(true);
    const finished = play([
      { type: "ToolStarted", name: "bash", args: {} },
      { type: "ToolFinished", name: "bash", output: "ok" },
    ]);
    expect(toolRunning(finished)).toBe(false);
  });

  it("marks running tools cancelled when the run is stopped", () => {
    const t = play([{ type: "ToolStarted", name: "bash", args: {} }, { type: "Cancelled" }]);
    expect(t.items.map((i) => (i.kind === "tool" ? i.state : i.kind))).toEqual(["user", "cancelled", "stopped"]);
  });

  it("shows a subagent's calls as steps of its delegate call", () => {
    const t = play([
      { type: "ToolStarted", name: "delegate", args: {}, id: "d1" },
      { type: "ToolStarted", name: "delegate", args: {}, id: "d2" },
      { type: "ToolStarted", name: "bash", args: { command: "ls" }, within: "d2" },
      { type: "ToolStarted", name: "bash", args: { command: "pwd" }, within: "d2" },
      { type: "ToolFinished", name: "bash", output: "a.txt", within: "d2" },
      { type: "ToolFinished", name: "delegate", output: "found" },
    ]);
    const tools = t.items.filter((i) => i.kind === "tool");
    expect(tools.map((i) => [i.state, i.steps ?? []])).toEqual([
      ["done", []],
      [
        "running",
        [
          { name: "bash", args: { command: "ls" }, output: "a.txt", state: "done" },
          { name: "bash", args: { command: "pwd" }, state: "running" },
        ],
      ],
    ]);
    const stopped = apply(t, { type: "Cancelled" }).items.find((i) => i.kind === "tool" && i.callId === "d2");
    expect(stopped?.kind === "tool" && stopped.steps?.map((s) => s.state)).toEqual(["done", "cancelled"]);
  });

  it("keeps when each step started and the subagent's status line, its time stopping when the call ends", () => {
    const progress = { within: "d1", max_steps: 25, context_limit: 200000, started_at: "2026-11-08T10:00:00Z" };
    const t = play([
      { type: "ToolStarted", name: "delegate", args: {}, id: "d1" },
      { type: "SubagentProgress", ...progress, steps: 1, context_tokens: 1200 },
      { type: "ToolStarted", name: "bash", args: { command: "ls" }, within: "d1", at: "2026-11-08T10:00:05Z" },
      { type: "SubagentProgress", ...progress, steps: 2, context_tokens: 1500 },
    ]);
    const running = t.items.find((i) => i.kind === "tool");
    expect(running?.kind === "tool" && running.steps?.[0].at).toBe("2026-11-08T10:00:05Z");
    expect(running?.kind === "tool" && running.subagent).toEqual({
      steps: 2,
      max_steps: 25,
      context_tokens: 1500,
      context_limit: 200000,
      started_at: "2026-11-08T10:00:00Z",
      ended_at: "",
    });
    const done = apply(t, { type: "ToolFinished", name: "delegate", output: "found" }).items.find((i) => i.kind === "tool");
    expect(done?.kind === "tool" && done.subagent?.ended_at).toBeTruthy();
  });

  it("shows a delegate call's status line and its steps' times from history", () => {
    const subagent = { steps: 3, max_steps: 25, context_tokens: 900, context_limit: 0, started_at: "a", ended_at: "b" };
    const [call] = fromHistory([
      {
        role: "tool",
        text: "delegate",
        call_id: "d1",
        steps: [{ name: "bash", args: {}, output: "ok", at: "2026-11-08T10:00:05Z" }],
        subagent,
      } as ShownMessage,
    ]).items;
    expect(call.kind === "tool" && [call.subagent, call.steps?.[0].at]).toEqual([subagent, "2026-11-08T10:00:05Z"]);
  });

  it("shows a handed-off agent's thinking apart from its text", () => {
    const t = play([
      { type: "Thinking", text: "The test expects a list." },
      { type: "TextDelta", text: "Running the tests." },
      { type: "Thinking", text: "It failed." },
      { type: "TextDelta", text: "Fixed it." },
    ]);
    expect(t.items.map((i) => (i.kind === "thinking" || i.kind === "assistant" ? `${i.kind}: ${i.text}` : i.kind))).toEqual([
      "user",
      "thinking: The test expects a list.",
      "assistant: Running the tests.",
      "thinking: It failed.",
      "assistant: Fixed it.",
    ]);
  });

  it("joins thinking that streams into one item", () => {
    const t = play([
      { type: "Thinking", text: "The test " },
      { type: "Thinking", text: "expects a list." },
      { type: "TextDelta", text: "Fixing it." },
      { type: "Thinking", text: "Done?" },
    ]);
    expect(t.items.filter((i) => i.kind === "thinking").map((i) => (i.kind === "thinking" ? i.text : ""))).toEqual([
      "The test expects a list.",
      "Done?",
    ]);
  });

  it("shows a call's one text argument next to its name", () => {
    expect(inlineArg({ detail: "pytest -q" })).toBe("pytest -q");
    expect(inlineArg({ command: "ls", timeout: 5 })).toBeUndefined();
    expect(inlineArg({ todos: [] })).toBeUndefined();
    expect(inlineArg({})).toBeUndefined();
    // What a call is for is no argument of its own: a bash call shows its command.
    expect(inlineArg({ purpose: "To see the files.", command: "ls" })).toBe("ls");
  });

  it("notes a message kept while an update installs, so its run later doesn't show it twice", () => {
    const t = play([{ type: "Held", id: "h1" }]);
    expect(t.items.map((i) => i.kind)).toEqual(["user", "held"]);
    expect(showedHeld(t, "h1")).toBe(true);
    expect(showedHeld(t, "h2")).toBe(false);
    expect(showedHeld(t, undefined)).toBe(false);
  });

  it("starts a new message after the run ends", () => {
    const t = apply(endRun(play([{ type: "TextDelta", text: "a" }])), { type: "TextDelta", text: "b" });
    expect(t.items.filter((i) => i.kind === "assistant")).toHaveLength(2);
  });

  it("shows errors, transcripts and history", () => {
    expect(
      kinds([
        { type: "Transcribed", text: "hi", language: "en" },
        { type: "Error", message: "x" },
      ]),
    ).toEqual(["user", "transcript", "error"]);
    const history = fromHistory([
      {
        role: "user",
        text: "q",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
      {
        role: "tool",
        text: "bash",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
      {
        role: "assistant",
        text: "a",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
    ]);
    expect(history.items.map((i) => i.kind)).toEqual(["user", "tool", "assistant"]);
  });

  it("shows a delegate call's task, the subagent's steps and its answer again in history", () => {
    const steps = [
      { name: "bash", args: { command: "grep -r token logs" }, output: "token=42", partial: false, at: "" },
      { name: "bash", args: { command: "cat log" }, output: "line…", partial: true, at: "" },
    ];
    const history = fromHistory([
      {
        role: "tool",
        text: "delegate",
        detail: "Find the token",
        output: "It's 42.",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
        steps,
      },
      {
        role: "tool",
        text: "bash",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
        steps: [],
      },
    ]);
    expect(history.items[0]).toMatchObject({
      kind: "tool",
      name: "delegate",
      args: { detail: "Find the token" },
      output: "It's 42.",
      state: "done",
      steps: [
        { name: "bash", args: { command: "grep -r token logs" }, output: "token=42", state: "done" },
        { name: "bash", args: { command: "cat log" }, output: "line…", state: "done", partial: true },
      ],
    });
    expect(history.items[0].kind === "tool" && history.items[0].steps?.[0]).not.toHaveProperty("partial");
    expect(history.items[1]).not.toHaveProperty("steps");
  });

  it("shows a handed-off agent's thinking and tool calls again in history", () => {
    const history = fromHistory([
      {
        role: "thinking",
        text: "The test expects a list.",
        detail: "",
        output: "",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
      {
        role: "tool",
        text: "Bash",
        detail: "pytest -q",
        output: "1 failed",
        dispatch_id: "",
        call_id: "",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
    ]);
    expect(history.items).toEqual([
      { kind: "thinking", id: 1, text: "The test expects a list." },
      { kind: "tool", id: 2, name: "Bash", args: { detail: "pytest -q" }, output: "1 failed", state: "done" },
    ]);
  });

  it("shows a call from history by its start, and in full once it has loaded", () => {
    const [preview, whole] = fromHistory([
      {
        role: "tool",
        text: "bash",
        detail: "seq 1 100",
        output: "1\n2…",
        dispatch_id: "",
        call_id: "c1",
        partial: true,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
      {
        role: "tool",
        text: "bash",
        detail: "ls",
        output: "a.txt",
        dispatch_id: "",
        call_id: "c2",
        partial: false,
        agent: "",
        held: "",
        untaken: false,
        resent: false,
        denied: false,
        message_id: "",
        voice: "",
        at: "",
      },
    ]).items;
    expect(preview).toEqual({
      kind: "tool",
      id: 1,
      name: "bash",
      args: { detail: "seq 1 100" },
      output: "1\n2…",
      state: "done",
      callId: "c1",
      partial: true,
    });
    expect(whole).toEqual({ kind: "tool", id: 2, name: "bash", args: { detail: "ls" }, output: "a.txt", state: "done", callId: "c2" });
    if (preview.kind !== "tool") throw new Error("not a tool call");
    expect(inlineArg(preview.args)).toBe("seq 1 100");
    const loaded = withWhole(preview, {
      name: "bash",
      args: { command: "seq 1 100", timeout: 5 },
      output: "1\n2\n3",
      outside: false,
      taints: false,
    });
    expect(loaded).toMatchObject({ args: { command: "seq 1 100", timeout: 5 }, output: "1\n2\n3", partial: false, callId: "c1" });
    expect(inlineArg(loaded.args)).toBeUndefined();
  });

  it("marks what was said in a live voice call and what the voice asked the assistant", () => {
    const shown = {
      detail: "",
      output: "",
      dispatch_id: "",
      call_id: "",
      partial: false,
      agent: "",
      held: "",
      untaken: false,
      resent: false,
      denied: false,
      message_id: "",
      at: "",
    };
    const t = fromHistory([
      { role: "user", text: "what's on today?", ...shown, voice: "said" },
      { role: "user", text: "List today's meetings", ...shown, voice: "asked" },
      { role: "assistant", text: "Two meetings.", ...shown, voice: "" },
      { role: "assistant", text: "You have two.", ...shown, voice: "said" },
    ]);
    expect(t.items.map((i) => ("voice" in i ? i.voice : undefined))).toEqual(["said", "asked", undefined, "said"]);
  });
});
