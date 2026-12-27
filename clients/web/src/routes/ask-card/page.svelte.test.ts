// @vitest-environment jsdom
import { flushSync, mount, tick, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalRequest, RunEvent } from "$lib/api/types";
import AskCard from "./+page.svelte";

const fakes = vi.hoisted(() => ({
  pageQuestions: { conversation: vi.fn(), ask: vi.fn(), answer: vi.fn(), events: vi.fn(), startNew: vi.fn() },
  conversations: { approvals: vi.fn() },
  runs: { inProgress: vi.fn() },
}));
vi.mock("$lib/api/client", () => ({
  DaemonClient: class {
    constructor() {
      Object.assign(this, fakes);
    }
  },
}));
vi.mock("$app/state", () => ({ page: { url: new URL("http://localhost/app/ask-card?plugin=trips") } }));
vi.mock("$app/paths", () => ({ resolve: (path: string) => `/app${path}` }));
vi.mock("$lib/askCard", async (original) => ({ ...(await original<object>()), askPage: async () => "" }));

const asks = (request: ApprovalRequest, interrupt_id = "i1") => ({ type: "ApprovalRequired" as const, interrupt_id, request });
const seat = asks({ kind: "question", question: "Which seat?", options: ["Aisle", "Window"] });

/** The events of each run, by its id. */
let ran: Record<string, RunEvent[]> = {};
let card: Record<string, unknown> | null = null;

async function open(): Promise<void> {
  card = mount(AskCard, { target: document.body });
  await settle();
}
async function settle(): Promise<void> {
  for (let i = 0; i < 20; i++) await tick();
  flushSync();
}
const text = () => document.body.textContent ?? "";
async function press(label: string): Promise<void> {
  const button = [...document.querySelectorAll("button")].find((b) => b.textContent?.trim() === label);
  if (!button) throw new Error(`No ${label} in: ${text()}`);
  button.click();
  await settle();
}
async function write(question: string): Promise<void> {
  const input = document.querySelector<HTMLInputElement>("form input")!;
  input.value = question;
  input.dispatchEvent(new Event("input", { bubbles: true }));
  await settle();
  document.querySelector("form")!.dispatchEvent(new SubmitEvent("submit", { bubbles: true, cancelable: true }));
  await settle();
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe(): void {}
      disconnect(): void {}
    },
  );
  fakes.pageQuestions.conversation.mockResolvedValue(null);
  fakes.pageQuestions.ask.mockResolvedValue({ thread_id: "t1", run_id: "r1" });
  fakes.pageQuestions.answer.mockResolvedValue({ run_id: "r2" });
  fakes.pageQuestions.events.mockImplementation(async function* (id: string) {
    yield* ran[id];
  });
  fakes.conversations.approvals.mockResolvedValue([]);
  fakes.runs.inProgress.mockResolvedValue([]);
});
afterEach(async () => {
  if (card) await unmount(card);
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

describe("the Ask card", () => {
  it("asks the assistant's question in place and goes on with its answer", async () => {
    ran = { r1: [{ type: "TextDelta", text: "One thing." }, seat], r2: [{ type: "TextDelta", text: "Booked." }, { type: "Done" }] };
    await open();
    await write("Book it");
    expect(text()).toContain("Which seat?");
    expect(document.querySelector(".scrim")).toBeNull();
    fakes.conversations.approvals.mockResolvedValue([seat]);
    await press("Aisle");
    expect(fakes.pageQuestions.answer).toHaveBeenCalledWith("t1", { i1: { choices: ["Aisle"] } });
    expect(text()).toContain("One thing.");
    expect(text()).toContain("Booked.");
    expect(text()).not.toContain("Which seat?");
  });

  it("answers several approvals together, once each has one", async () => {
    const save = (id: string) => asks({ tool: id, command: id }, id);
    ran = { r1: [save("a"), save("b")], r2: [{ type: "Done" }] };
    await open();
    await write("Save both");
    fakes.conversations.approvals.mockResolvedValue([save("a"), save("b")]);
    await press("Approve");
    expect(fakes.pageQuestions.answer).not.toHaveBeenCalled();
    await press("Reject");
    const [, decisions] = fakes.pageQuestions.answer.mock.calls[0];
    expect(decisions).toEqual({ a: { approved: true, reason: null }, b: { approved: false, reason: null } });
  });

  it("shows what already waits when the page opens", async () => {
    fakes.pageQuestions.conversation.mockResolvedValue("t1");
    fakes.conversations.approvals.mockResolvedValue([seat]);
    await open();
    expect(text()).toContain("Which seat?");
  });

  it("sends nothing for one answered elsewhere meanwhile, and says so", async () => {
    ran = { r1: [seat] };
    await open();
    await write("Book it");
    await press("Aisle");
    expect(fakes.pageQuestions.answer).not.toHaveBeenCalled();
    expect(text()).toContain("answered elsewhere");
    expect(text()).not.toContain("Which seat?");
  });

  it("asks again when the answer couldn't be sent", async () => {
    ran = { r1: [seat] };
    await open();
    await write("Book it");
    fakes.conversations.approvals.mockResolvedValue([seat]);
    fakes.pageQuestions.answer.mockRejectedValue(new Error("away"));
    await press("Aisle");
    expect(text()).toContain("away");
    expect(text()).toContain("Which seat?");
  });

  it("leaves a plugin's install to the conversation", async () => {
    ran = { r1: [asks({ kind: "plugin", name: "gmail" })] };
    await open();
    await write("Read my mail");
    expect(text()).toContain("open it to go on");
    expect(text()).not.toContain("Approve");
  });

  it("offers a reply's choices as buttons", async () => {
    ran = { r1: [{ type: "TextDelta", text: "Save it? <!-- choices: Yes | No -->" }, { type: "Done" }] };
    await open();
    await write("Hi");
    await press("Yes");
    expect(fakes.pageQuestions.ask).toHaveBeenLastCalledWith("trips", "Yes", "");
  });
});
