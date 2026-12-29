// @vitest-environment jsdom
import { flushSync, mount, tick, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EventHub } from "$lib/api/eventHub";
import type { ApprovalRequest, RunEvent } from "$lib/api/types";
import { GONE, OFFER } from "$lib/askCard";
import { askCardShown } from "$lib/askCardShown.svelte";
import { pagesOrigin } from "$lib/pages";
import { askPanel } from "$lib/sidebar.svelte";
import AskPanel from "./AskPanel.svelte";

const fakes = vi.hoisted(() => ({
  pageQuestions: { conversation: vi.fn(), ask: vi.fn(), answer: vi.fn(), startNew: vi.fn() },
  conversations: { approvals: vi.fn(), live: vi.fn(), list: vi.fn() },
  followRunBatches: vi.fn(),
  opened: vi.fn(),
  daemon: {} as Record<string, unknown>,
}));
vi.mock("$lib/api/client", () => ({
  DaemonClient: class {
    constructor() {
      Object.assign(this, fakes);
    }
  },
}));
vi.mock("$lib/daemon.svelte", () => ({
  useDaemon: () => fakes.daemon,
  resource: (load: (client: unknown) => Promise<unknown>) => {
    const loaded = $state<{ data: unknown }>({ data: undefined });
    void load(fakes).then((data) => (loaded.data = data));
    return loaded;
  },
}));
vi.mock("$lib/ui/openConversation", () => ({ openConversation: vi.fn() }));
vi.mock("$lib/askCard", async (original) => ({ ...(await original<object>()), askPage: async () => "The trip: Lisbon" }));

const asks = (request: ApprovalRequest, interrupt_id = "i1") => ({ type: "ApprovalRequired" as const, interrupt_id, request });
const seat = asks({ kind: "question", question: "Which seat?", options: ["Aisle", "Window"] });

/** The events of each run, by its id. */
let ran: Record<string, RunEvent[]> = {};
let hub: EventHub;
let panel: Record<string, unknown> | null = null;
const page = {} as Window;

async function settle(): Promise<void> {
  for (let i = 0; i < 30; i++) await tick();
  flushSync();
}
async function fromPage(data: unknown): Promise<void> {
  window.dispatchEvent(Object.assign(new Event("message"), { data, source: page, origin: pagesOrigin(window.location) }));
  await settle();
}
async function show({ open = true } = {}): Promise<void> {
  if (askPanel.collapsed === open) askPanel.toggle();
  panel = mount(AskPanel, { target: document.body, props: { plugin: "trips", frame: { contentWindow: page } as HTMLIFrameElement } });
  await settle();
  await fromPage({ type: OFFER, about: "Lisbon" });
}
const text = () => document.body.textContent ?? "";
const tab = () => document.querySelector<HTMLButtonElement>(".tab");
const isOpen = () => document.querySelector(".panel")!.classList.contains("open");
async function press(label: string): Promise<void> {
  const button = [...document.querySelectorAll("button")].find((b) => (b.textContent?.trim() || b.ariaLabel) === label);
  if (!button) throw new Error(`No ${label} in: ${text()}`);
  button.click();
  await settle();
}
async function write(question: string): Promise<void> {
  const input = document.querySelector<HTMLTextAreaElement>(".panel textarea")!;
  input.value = question;
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  await settle();
}

const shot = () => new File(["png"], "image.png", { type: "image/png" });
const chips = () => [...document.querySelectorAll(".chip-name")].map((c) => c.textContent);
/** Files on their way in, as a paste or a drop brings them; jsdom has neither event's data. */
async function bring(type: "paste" | "drop", target: string, data: object): Promise<Event> {
  const key = type === "paste" ? "clipboardData" : "dataTransfer";
  const event = Object.assign(new Event(type, { bubbles: true, cancelable: true }), { [key]: data });
  document.querySelector(target)!.dispatchEvent(event);
  await settle();
  return event;
}

beforeEach(() => {
  vi.resetAllMocks();
  URL.createObjectURL = () => "blob:shot";
  URL.revokeObjectURL = () => {};
  Element.prototype.scrollTo = () => {};
  hub = new EventHub();
  fakes.daemon = { client: { clientId: "c" }, hub, chats: { opened: fakes.opened }, notices: { report: vi.fn(), notify: vi.fn() } };
  fakes.opened.mockResolvedValue(null);
  fakes.pageQuestions.conversation.mockResolvedValue(null);
  fakes.pageQuestions.ask.mockResolvedValue({ thread_id: "t1", run_id: "r1" });
  fakes.pageQuestions.answer.mockResolvedValue({ run_id: "r2" });
  fakes.followRunBatches.mockImplementation(async function* (id: string) {
    yield ran[id];
  });
  fakes.conversations.approvals.mockResolvedValue([]);
  fakes.conversations.live.mockResolvedValue({ messages: [], runs: [] });
  fakes.conversations.list.mockResolvedValue([]);
});
afterEach(async () => {
  if (panel) await unmount(panel);
  document.body.replaceChildren();
});

describe("the Ask card", () => {
  it("has a tab only while the page offers it, and says what the page is about", async () => {
    await show({ open: false });
    expect(tab()).not.toBeNull();
    expect(document.querySelector("h2")?.textContent).toBe("Lisbon");
    await fromPage({ type: OFFER, about: "Rome" });
    expect(document.querySelector("h2")?.textContent).toBe("Rome");
    await fromPage({ type: GONE });
    expect(tab()).toBeNull();
  });

  it("opens from the tab, closes with Esc and ×, and is kept as it was left", async () => {
    await show({ open: false });
    expect(isOpen()).toBe(false);
    tab()!.click();
    await settle();
    expect(isOpen()).toBe(true);
    expect(localStorage.getItem("lo9i.askPanel")).toBe("open");
    document.querySelector("textarea")!.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await settle();
    expect(isOpen()).toBe(false);
    expect(localStorage.getItem("lo9i.askPanel")).toBe("collapsed");
    tab()!.click();
    await settle();
    await press("Close");
    expect(isOpen()).toBe(false);
  });

  it("marks the tab while its conversation waits for the user", async () => {
    fakes.pageQuestions.conversation.mockResolvedValue("t1");
    fakes.conversations.list.mockResolvedValue([{ thread_id: "t1", waiting: true }]);
    await show({ open: false });
    expect(document.querySelector(".tab .dot")).not.toBeNull();
    expect(askCardShown.threadId).toBeNull();
    tab()!.click();
    await settle();
    expect(askCardShown.threadId).toBe("t1");
  });

  it("shows the conversation as it is, and what waits there", async () => {
    fakes.pageQuestions.conversation.mockResolvedValue("t1");
    fakes.conversations.live.mockResolvedValue({
      messages: [
        { role: "user", text: "Any flight?" },
        { role: "assistant", text: "One, on Friday." },
      ],
      runs: [],
    });
    fakes.conversations.approvals.mockResolvedValue([seat]);
    await show();
    for (const shown of ["Any flight?", "One, on Friday.", "Which seat?"]) expect(text()).toContain(shown);
  });

  it("asks with what the page shows, and the assistant's question is answered in place", async () => {
    ran = { r1: [{ type: "TextDelta", text: "One thing." }, seat], r2: [{ type: "TextDelta", text: "Booked." }, { type: "Done" }] };
    await show();
    await write("Book it");
    expect(fakes.pageQuestions.ask).toHaveBeenCalledWith("trips", "Book it", [], "The trip: Lisbon");
    // It stays out of the open conversations.
    expect(fakes.opened).not.toHaveBeenCalled();
    expect(document.querySelector(".scrim")).toBeNull();
    fakes.conversations.approvals.mockResolvedValue([seat]);
    await press("Aisle");
    expect(fakes.pageQuestions.answer).toHaveBeenCalledWith("t1", { i1: { choices: ["Aisle"] } });
    for (const shown of ["Book it", "One thing.", "Booked."]) expect(text()).toContain(shown);
    expect(text()).not.toContain("Which seat?");
  });

  it("answers several approvals together, once each has one", async () => {
    const save = (id: string) => asks({ tool: id, command: id }, id);
    ran = { r1: [save("a"), save("b")], r2: [{ type: "Done" }] };
    await show();
    await write("Save both");
    fakes.conversations.approvals.mockResolvedValue([save("a"), save("b")]);
    await press("Approve");
    expect(fakes.pageQuestions.answer).not.toHaveBeenCalled();
    await press("Reject");
    const [, decisions] = fakes.pageQuestions.answer.mock.calls[0];
    expect(decisions).toEqual({ a: { approved: true, reason: null }, b: { approved: false, reason: null } });
  });

  it("sends nothing for one answered elsewhere meanwhile, and says so", async () => {
    ran = { r1: [seat] };
    await show();
    await write("Book it");
    await press("Aisle");
    expect(fakes.pageQuestions.answer).not.toHaveBeenCalled();
    expect(text()).toContain("answered elsewhere");
    expect(text()).not.toContain("Which seat?");
  });

  it("asks again when the answer couldn't be sent, and keeps a question that couldn't", async () => {
    ran = { r1: [seat] };
    await show();
    await write("Book it");
    fakes.conversations.approvals.mockResolvedValue([seat]);
    fakes.pageQuestions.answer.mockRejectedValue(new Error("away"));
    await press("Aisle");
    expect(text()).toContain("away");
    expect(text()).toContain("Which seat?");
    fakes.pageQuestions.ask.mockRejectedValue(new Error("away"));
    await write("Never mind");
    expect(document.querySelector("textarea")!.value).toBe("Never mind");
    expect(text()).toContain("Which seat?");
  });

  it("leaves a plugin's install to the conversation", async () => {
    ran = { r1: [asks({ kind: "plugin", name: "gmail" })] };
    await show();
    await write("Read my mail");
    expect(text()).toContain("open it to go on");
    expect(text()).not.toContain("Approve");
  });

  it("offers a reply's choices as buttons", async () => {
    ran = { r1: [{ type: "TextDelta", text: "Save it? <!-- choices: Yes | No -->" }, { type: "Done" }] };
    await show();
    await write("Hi");
    expect(text()).not.toContain("choices:");
    await press("Yes");
    expect(fakes.pageQuestions.ask).toHaveBeenLastCalledWith("trips", "Yes", [], "The trip: Lisbon");
  });

  it("shows what's written in the conversation elsewhere, but not its own runs twice", async () => {
    ran = { r1: [{ type: "TextDelta", text: "Yes." }, { type: "Done" }] };
    await show();
    await write("Hi");
    hub.dispatch({ kind: "run_finished", data: { run_id: "r1", thread_id: "t1" } } as never);
    await settle();
    expect(fakes.conversations.live).not.toHaveBeenCalled();
    fakes.pageQuestions.conversation.mockResolvedValue("t1");
    fakes.conversations.live.mockResolvedValue({ messages: [{ role: "user", text: "From Chat" }], runs: [] });
    hub.dispatch({ kind: "run", data: { run_id: "r9", thread_id: "t1" } } as never);
    await settle();
    expect(text()).toContain("From Chat");
  });

  it("takes a screenshot pasted only as a clipboard item, shows it and sends it alone", async () => {
    ran = { r1: [{ type: "Done" }] };
    await show();
    const pasted = await bring("paste", ".panel textarea", { files: [], items: [{ kind: "file", getAsFile: shot }] });
    expect(pasted.defaultPrevented).toBe(true);
    expect(document.querySelector(".chip img")?.getAttribute("src")).toBe("blob:shot");
    const [name] = chips();
    expect(name).toMatch(/^pasted-\d{6}\.png$/);
    await write("");
    const [, question, files] = fakes.pageQuestions.ask.mock.calls[0];
    expect([question, files.map((f: File) => f.name)]).toEqual(["", [name]]);
    expect(chips()).toEqual([]);
    expect(document.querySelector(".mine")?.textContent).toContain(name);
  });

  it("takes files dropped anywhere on the panel, and gives them back when they couldn't be sent", async () => {
    fakes.pageQuestions.ask.mockRejectedValue(new Error("away"));
    await show();
    const file = new File(["x"], "plan.pdf", { type: "application/pdf" });
    await bring("drop", ".exchange", { types: ["Files"], files: [file], items: [] });
    expect(chips()).toEqual(["plan.pdf"]);
    await write("Read it");
    expect(fakes.pageQuestions.ask).toHaveBeenCalledWith("trips", "Read it", [file], "The trip: Lisbon");
    expect(chips()).toEqual(["plan.pdf"]);
    expect(document.querySelector("textarea")!.value).toBe("Read it");
  });

  it("keeps what's written while a reply is on its way", async () => {
    let finish = () => {};
    fakes.followRunBatches.mockImplementation(async function* () {
      await new Promise<void>((done) => (finish = done));
      yield [{ type: "Done" }];
    });
    await show();
    await write("First");
    await write("Second");
    expect(fakes.pageQuestions.ask).toHaveBeenCalledTimes(1);
    expect(document.querySelector("textarea")!.value).toBe("Second");
    finish();
    await settle();
    await write("Second");
    expect(fakes.pageQuestions.ask).toHaveBeenCalledTimes(2);
  });
});
