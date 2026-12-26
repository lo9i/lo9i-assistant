import { describe, expect, it, vi } from "vitest";
import type { Handoff } from "./api/types";
import { goOnIn, startIn } from "./workOn";

function setup(handed: Handoff | null, shown: "shown" | "gone" = "shown") {
  const queue = vi.fn();
  const chats = { show: vi.fn(async () => shown), find: () => ({ queue }) };
  const conversations = { agent: async () => handed, handTo: vi.fn(async () => handed as Handoff) };
  return { queue, conversations, go: () => goOnIn(chats, conversations, "owner:abc", "claude", "/app", "Address #31") };
}
const claude = { server: "claude-code", command: "claude", name: "Claude Code", folder: "/app-worktree" };

describe("goOnIn", () => {
  it("sends the brief in the conversation, still with its agent, where it works", async () => {
    const { queue, conversations, go } = setup(claude);
    expect(await go()).toBe(true);
    expect(conversations.handTo).not.toHaveBeenCalled();
    expect(queue).toHaveBeenCalledWith("Address #31", []);
  });

  it("hands it again when the assistant took it back", async () => {
    const { queue, conversations, go } = setup(null);
    expect(await go()).toBe(true);
    expect(conversations.handTo).toHaveBeenCalledWith("owner:abc", "claude", "/app");
    expect(queue).toHaveBeenCalled();
  });

  it("sends nothing when it's gone", async () => {
    const { queue, go } = setup(claude, "gone");
    expect(await go()).toBe(false);
    expect(queue).not.toHaveBeenCalled();
  });
});

describe("startIn", () => {
  function starting(handTo: () => Promise<Handoff>) {
    const chat = { getSnapshot: () => ({ threadId: "owner:new" }) as never, send: vi.fn(async () => {}) };
    const chats = { startNew: async () => chat, closeChat: vi.fn(async () => {}) };
    const conversations = { handTo: vi.fn(handTo), delete: vi.fn(async () => {}), keepWorkingOn: vi.fn(async () => {}) };
    const options = { brief: "Fix it", link: "lo9i:cause/c1", report: vi.fn() };
    return { chat, chats, conversations, go: () => startIn(chats, conversations as never, "claude", "/app", options) };
  }

  it("hands a new conversation to the agent, keeps what it works on and sends the brief", async () => {
    const { chat, conversations, go } = starting(async () => claude);
    expect(await go()).toEqual(claude);
    expect(conversations.handTo).toHaveBeenCalledWith("owner:new", "claude", "/app");
    expect(conversations.keepWorkingOn).toHaveBeenCalledWith("lo9i:cause/c1", "owner:new");
    expect(chat.send).toHaveBeenCalledWith("Fix it", []);
  });

  it("leaves no empty conversation when the agent can't be handed one", async () => {
    const { chat, chats, conversations, go } = starting(async () => {
      throw new Error("No plugin brings /claude.");
    });
    await expect(go()).rejects.toThrow("No plugin");
    expect(chats.closeChat).toHaveBeenCalledWith(chat);
    expect(conversations.delete).toHaveBeenCalledWith("owner:new");
    expect(chat.send).not.toHaveBeenCalled();
  });
});
