import { render } from "svelte/server";
import { describe, expect, it, vi } from "vitest";
import type { ChatItem } from "$lib/chat/transcript";
import { t } from "$lib/i18n.svelte";
import { ticketBrief } from "$lib/pages";
import Thread from "./Thread.svelte";

// Markdown is cleaned with the browser's DOM, which a server render hasn't got; the text is enough here.
vi.mock("$lib/markdown", () => ({
  markdown: (text: string) => text,
  markdownParts: (text: string) => [{ kind: "html", html: text }],
}));

const reply: ChatItem = { kind: "assistant", id: 1, text: "Done." };
const routed: ChatItem = { kind: "assistant", id: 2, text: "→ Continued in “Trip”.", dispatchId: "d1" };
const props = { thinking: false, name: "lo9i", onsuggest: () => {} };

const push: ChatItem = { kind: "tool", id: 4, name: "bash", args: { command: "git push" }, callId: "c1", state: "running" };
const waiting = (tainted = false) => ({ callId: "c1", tainted, answer: () => {} });

describe("Thread", () => {
  it("suggests the user's open loops on an empty conversation, else the fixed suggestions", () => {
    const todos = render(Thread, { props: { ...props, items: [], todos: [{ id: "l1", text: "Call the bank" }] } }).body;
    expect(todos).toContain(">Call the bank<");
    expect(todos).not.toContain("What do you remember about me?");
    const none = render(Thread, { props: { ...props, items: [], todos: [] } }).body;
    expect(none).toContain("What do you remember about me?");
    const cards = render(Thread, { props: { ...props, items: [], cards: [{ card: "Expenses", text: "Edenor — $55.498" }] } }).body;
    expect(cards).toContain("Edenor — $55.498");
    expect(cards).not.toContain("What do you remember about me?");
  });

  it("offers to open a message's files, two of the same name too, once it was received and where they can be", () => {
    const sent: ChatItem = { kind: "user", id: 9, text: "look", files: ["shot.png", "shot.png"] };
    const chips = (item: ChatItem, onfile?: () => void) =>
      render(Thread, { props: { ...props, items: [item], onfile } }).body.match(/<button[^>]*class="file/g)?.length ?? 0;
    expect(chips(sent, () => {})).toBe(2);
    expect(chips(sent)).toBe(0);
    expect(chips({ ...sent, note: "waiting" }, () => {})).toBe(0);
  });

  it("shows a call waiting for approval as waiting, with its answers in place, instead of running", () => {
    const { body } = render(Thread, { props: { ...props, items: [push], waiting: waiting() } });
    expect(body).toContain("Waiting for your approval");
    expect(body).not.toContain('class="dots');
    for (const label of [">Deny<", ">Approve for session<", ">Approve<"]) expect(body).toContain(label);
    expect(body).not.toContain("btn--danger");
  });

  it("offers no Approve for session for a tainted run's approval, and no answers on another call", () => {
    const tainted = render(Thread, { props: { ...props, items: [push], waiting: waiting(true) } }).body;
    expect(tainted).toContain(">Approve<");
    expect(tainted).not.toContain("Approve for session");
    const other = render(Thread, { props: { ...props, items: [{ ...push, callId: "c2" }], waiting: waiting() } }).body;
    expect(other).not.toContain("Waiting for your approval");
    expect(other).toContain('class="dots');
  });

  it("marks a call the user rejected as denied, in red", () => {
    const { body } = render(Thread, { props: { ...props, items: [{ ...push, state: "done", denied: true }] } });
    expect(body).toMatch(/class="denied[^"]*">denied</);
  });

  it("copies a reply from its corner, with no row of buttons under it", () => {
    const { body } = render(Thread, { props: { ...props, items: [reply] } });
    const bubble = body.slice(body.indexOf("assistant-bubble"), body.indexOf("Done."));
    expect(bubble).toContain('aria-label="Copy"');
    expect(body).not.toContain("message-footer");
  });

  it("keeps Move under a message the inbox sent on", () => {
    const { body } = render(Thread, { props: { ...props, items: [routed], onmove: () => {} } });
    expect(body).toContain('aria-label="Move"');
    expect(body).toContain("message-footer");
  });

  it("marks the messages' text for finding, and shows no find bar until Cmd+F", () => {
    const asked: ChatItem = { kind: "user", id: 3, text: "Plan the trip", files: [] };
    const { body } = render(Thread, { props: { ...props, items: [asked, reply], findable: true } });
    expect(body).toMatch(/user-bubble[^>]*data-findable/);
    expect(body).toMatch(/class="prose[^>]*data-findable/);
    expect(body).not.toContain("Find in conversation");
  });

  it("opens at the newest message with no Go to bottom link", () => {
    const { body } = render(Thread, { props: { ...props, items: [reply, routed] } });
    expect(body).not.toContain("Go to bottom");
  });

  it("shows a task for the agent collapsed under its name, apart from the user's messages", () => {
    const brief: ChatItem = { kind: "brief", id: 4, text: "Fix the failing tests", agent: "Claude Code" };
    const { body } = render(Thread, { props: { ...props, items: [brief, reply] } });
    expect(body).toContain("Task for Claude Code");
    expect(body).toContain('<details class="tool brief');
    expect(body).not.toContain("<details open");
    // Only a `.row.user` can be pinned over the thread.
    expect(body).not.toContain("row user");
    expect(body).not.toContain("user-bubble");
  });

  it("shows what a page handed the agent as one line, its whole text folded under it", () => {
    const ticket = { tracker: "GitHub", key: "me/app#12", title: "Crash", url: "https://github.com/me/app/pull/12", text: "Fix the null" };
    const handed: ChatItem = { kind: "user", id: 4, text: ticketBrief(ticket, t, true), files: [] };
    const { body } = render(Thread, { props: { ...props, items: [handed, reply] } });
    expect(body).toMatch(
      /<details class="handed[^>]*><summary[\s\S]*Address PR me\/app#12<\/summary>[\s\S]*Fix the null[\s\S]*<\/details>/,
    );
    expect(body).not.toContain("<details open");
    const plain: ChatItem = { kind: "user", id: 5, text: "Fix the null", files: [] };
    expect(render(Thread, { props: { ...props, items: [plain] } }).body).not.toContain("<details");
  });

  it("shows the last reply's choices as buttons, without its marker", () => {
    const asks: ChatItem = { kind: "assistant", id: 4, text: "Push it?\n\n<!-- choices: Yes | No -->" };
    const { body } = render(Thread, { props: { ...props, items: [asks], onchoose: () => {} } });
    expect(body).not.toContain("choices:");
    expect(body).toContain('class="choices');
    expect(body).toMatch(/>Yes<\/button>[\s\S]*>No<\/button>/);
  });

  it("shows no choices while a reply runs, nor under a reply that was answered", () => {
    const asks: ChatItem = { kind: "assistant", id: 4, text: "Push it?\n\n<!-- choices: Yes | No -->" };
    const answer: ChatItem = { kind: "user", id: 5, text: "Not yet", files: [] };
    expect(render(Thread, { props: { ...props, items: [asks] } }).body).not.toContain('class="choices');
    const answered = render(Thread, { props: { ...props, items: [asks, answer], onchoose: () => {} } });
    expect(answered.body).not.toContain('class="choices');
  });

  it("pins no message over a thread that hasn't scrolled", () => {
    const asked: ChatItem = { kind: "user", id: 3, text: "Plan the trip", files: [] };
    const { body } = render(Thread, { props: { ...props, items: [asked, reply] } });
    expect(body).toContain("Plan the trip");
    expect(body).not.toContain('class="asked');
  });
});
