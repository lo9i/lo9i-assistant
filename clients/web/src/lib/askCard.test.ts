import { describe, expect, it, vi } from "vitest";
import { answered, askPage, cardConversation, CONTEXT, CONVERSATION, conversationToOpen, NO_ANSWER, OPEN_CONVERSATION } from "./askCard";

describe("answered", () => {
  it("streams the text, shows tools, and ends", () => {
    let state = answered(NO_ANSWER, { type: "ToolStarted", name: "scan", args: {} });
    expect(state.status).toBe("tool");
    state = answered(state, { type: "ToolFinished", name: "scan", output: "" });
    state = answered(state, { type: "TextDelta", text: "On " });
    state = answered(state, { type: "TextDelta", text: "HomeNet." });
    expect(answered(state, { type: "Done" })).toEqual({ text: "On HomeNet.", status: "done", error: "" });
  });

  it("leaves a subagent's tools out", () => {
    const state = { ...NO_ANSWER, status: "working" as const };
    expect(answered(state, { type: "ToolStarted", name: "x", args: {}, within: "c1" })).toBe(state);
  });

  it("stays waiting for the user's answer after the run ends", () => {
    const waiting = answered(NO_ANSWER, { type: "ApprovalRequired", interrupt_id: "i", request: {} as never });
    expect(answered(waiting, { type: "Done" }).status).toBe("waiting");
  });

  it("says the error", () => {
    expect(answered(NO_ANSWER, { type: "Error", message: "Over budget" })).toMatchObject({ status: "error", error: "Over budget" });
  });
});

describe("askPage", () => {
  it("takes the page's answer with the same id, only from the page", async () => {
    const own = new EventTarget() as unknown as Window;
    const parent = { postMessage: vi.fn() } as unknown as Window;
    const asked = askPage(parent, "http://localhost:8001", own, 1000);
    const { id } = (parent.postMessage as ReturnType<typeof vi.fn>).mock.calls[0][0] as { id: string };
    const send = (origin: string, source: unknown, data: unknown) =>
      own.dispatchEvent(Object.assign(new Event("message"), { origin, source, data }));
    send("http://evil:1", parent, { type: CONTEXT, id, context: "no" });
    send("http://localhost:8001", {}, { type: CONTEXT, id, context: "no" });
    send("http://localhost:8001", parent, { type: CONTEXT, id, context: "On HomeNet" });
    expect(await asked).toBe("On HomeNet");
  });

  it("asks without it when the page doesn't answer", async () => {
    vi.useFakeTimers();
    const asked = askPage({ postMessage: () => {} } as unknown as Window, "o", new EventTarget() as unknown as Window, 50);
    vi.advanceTimersByTime(60);
    expect(await asked).toBe("");
    vi.useRealTimers();
  });
});

describe("conversationToOpen", () => {
  it("opens only what the app's own documents ask", () => {
    const data = { type: OPEN_CONVERSATION, threadId: "t1" };
    expect(conversationToOpen({ origin: "http://localhost:8000", data }, "http://localhost:8000")).toBe("t1");
    expect(conversationToOpen({ origin: "http://localhost:8001", data }, "http://localhost:8000")).toBeNull();
  });
});

describe("cardConversation", () => {
  it("is heard only from the app's own documents", () => {
    const data = { type: CONVERSATION, threadId: "t1", asked: true };
    expect(cardConversation({ origin: "http://localhost:8000", data }, "http://localhost:8000")).toEqual({ threadId: "t1", asked: true });
    expect(cardConversation({ origin: "http://localhost:8001", data }, "http://localhost:8000")).toBeNull();
    const none = { type: CONVERSATION, threadId: null, asked: false };
    expect(cardConversation({ origin: "o", data: none }, "o")).toEqual({ threadId: null, asked: false });
  });
});
