import { describe, expect, it, vi } from "vitest";
import type { Handoff } from "./api/types";
import { goOnIn } from "./workOn";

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
