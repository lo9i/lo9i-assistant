import { describe, expect, it } from "vitest";
import type { Conversation } from "../api/types";
import type { ChatSnapshot } from "./controller";
import { openList } from "./openList";
import { empty } from "./transcript";

const state = (threadId: string, change: Partial<ChatSnapshot> = {}): ChatSnapshot => ({
  threadId,
  inboxId: "inbox",
  transcript: empty,
  busy: false,
  mirroring: false,
  approval: null,
  queued: [],
  ...change,
});
const conversation = (thread_id: string, title: string, inbox = false) => ({ thread_id, title, inbox }) as Conversation;

describe("openList", () => {
  it("lists the open conversations, then others with something working, with what each is doing", () => {
    const open = {
      chats: [
        { key: "", state: state("inbox") },
        { key: "a", state: state("t1", { busy: true }) },
        { key: "b", state: state("t2", { approval: {} as ChatSnapshot["approval"] }) },
        { key: "c", state: state("t9") },
      ],
      activeKey: "a",
    };
    const conversations = [
      conversation("inbox", "Quick questions", true),
      conversation("t1", "Trip"),
      conversation("t2", "Taxes"),
      conversation("t3", "Calendar"),
    ];
    const items = openList(open, conversations, ["t3", "t2", "job:x"]);
    expect(items.map((i) => [i.key, i.title, i.active, i.running, i.waiting])).toEqual([
      ["a", "Trip", true, true, false],
      ["b", "Taxes", false, true, true],
      ["c", "New conversation", false, false, false],
      [null, "Calendar", false, true, false],
    ]);
  });

  it("lists one waiting for the user's answer though nothing runs there, open here or not", () => {
    const open = { chats: [{ key: "a", state: state("t1") }], activeKey: "a" };
    const asks = (id: string, title: string) => ({ ...conversation(id, title), waiting: true });
    const conversations = [asks("t1", "Trip"), asks("t2", "Flights"), conversation("t3", "Taxes"), conversation("t4", "Garden")];
    const items = openList(open, conversations, ["t3"], ["t3"]);
    expect(items.map((i) => [i.key, i.title, i.running, i.waiting])).toEqual([
      ["a", "Trip", false, true],
      [null, "Flights", false, true],
      [null, "Taxes", true, true],
    ]);
  });

  it("names an anonymous conversation with no messages yet", () => {
    const open = { chats: [{ key: "a", state: state("owner:anon-0123456789ab") }], activeKey: "a" };
    expect(openList(open, [], []).map((i) => i.title)).toEqual(["Anonymous conversation"]);
  });

  it("leaves a plugin page's out, open here or waiting elsewhere", () => {
    const open = { chats: [{ key: "a", state: state("t1") }], activeKey: "a" };
    const asked = (id: string) => ({ ...conversation(id, "Lisbon"), page: "trips", waiting: true });
    expect(openList(open, [asked("t1"), asked("t2")], ["t1", "t2"])).toEqual([]);
  });

  it("leaves the inbox out, open here or working elsewhere", () => {
    const open = { chats: [{ key: "a", state: state("t1") }], activeKey: "a" };
    const conversations = [conversation("inbox", "Quick questions", true), conversation("t1", "Trip")];
    expect(openList(open, conversations, ["inbox"]).map((i) => i.threadId)).toEqual(["t1"]);
    const shown = { chats: [{ key: "", state: state("inbox", { busy: true }) }], activeKey: "" };
    expect(openList(shown, conversations, [])).toEqual([]);
  });
});
