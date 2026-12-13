import { describe, expect, it } from "vitest";
import type { ShownMessage } from "$lib/api/types";
import { messageIdOf, wasReceived } from "./received";
import type { ChatItem } from "./transcript";

const user = (id: number, extra: object = {}) => ({ kind: "user" as const, id, text: `m${id}`, files: [], ...extra });
const shown = (text: string, message_id: string) => ({ role: "user", text, message_id }) as ShownMessage;

describe("messageIdOf", () => {
  it("takes the id history gave", () => {
    const item = user(1, { messageId: "a" });
    expect(messageIdOf([item], item, [])).toBe("a");
  });

  it("finds a message shown live at its place from the end of history", () => {
    const old = user(1, { messageId: "a" });
    const live = user(3);
    const items: ChatItem[] = [old, { kind: "assistant", id: 2, text: "hi" }, live];
    expect(messageIdOf(items, live, [shown("m1", "a"), shown("m3", "b")])).toBe("b");
  });

  it("finds the conversation's first message, shown live, from a copy of its item", () => {
    const first = user(1);
    const items: ChatItem[] = [first, { kind: "tool", id: 2, name: "bash", args: {}, state: "running" } as ChatItem];
    // The page keeps the item it was asked about as its own copy (a proxy of Svelte's state), not the same object.
    expect(messageIdOf(items, { ...first }, [shown("m1", "a")])).toBe("a");
  });

  it("finds a later message shown live from a copy too, not the one before it", () => {
    const old = user(1, { messageId: "a" });
    const live = user(3);
    const items: ChatItem[] = [old, { kind: "assistant", id: 2, text: "hi" }, live];
    expect(messageIdOf(items, { ...live }, [shown("m1", "a"), shown("m3", "b")])).toBe("b");
  });

  it("is null for a message the chat no longer shows", () => {
    expect(messageIdOf([user(1)], user(9), [shown("m1", "a")])).toBeNull();
  });

  it("is null before history holds it", () => {
    const live = user(1);
    expect(messageIdOf([live], live, [])).toBeNull();
  });
});

describe("wasReceived", () => {
  it("leaves out what a voice call said and what an agent hasn't taken", () => {
    expect(wasReceived(user(1))).toBe(true);
    expect(wasReceived(user(1, { voice: "said" }))).toBe(false);
    expect(wasReceived(user(1, { note: "waiting" }))).toBe(false);
  });
});
