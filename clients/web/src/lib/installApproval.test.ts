import { describe, expect, it } from "vitest";
import type { Asking } from "./api/types";
import { asksOwnerToInstall } from "./installApproval";

const asked = (over: Partial<Asking> = {}): Asking => ({
  thread_id: "",
  interrupt_id: "i1",
  request: {
    tool: "plugins from https://github.com/lo9i/lo9i-assistant-extras",
    reason: "the device Mac wants this to run code on this computer",
    command: "projects: {bin}/projects-mcp\nnotes: a skill with scripts/add.py",
  },
  device: "Mac",
  chat_only: true,
  ...over,
});

describe("asksOwnerToInstall", () => {
  it("is the owner's approval of a plugin being installed", () => {
    expect(asksOwnerToInstall(asked(), ["projects"])).toBe(true);
    expect(asksOwnerToInstall(asked(), ["notes"])).toBe(true);
  });

  it("isn't another plugin's, a conversation's or a job's", () => {
    expect(asksOwnerToInstall(asked(), ["telegram"])).toBe(false);
    expect(asksOwnerToInstall(asked({ thread_id: "owner:1" }), ["projects"])).toBe(false);
    expect(asksOwnerToInstall(asked({ device: undefined, job: "cleanup" }), ["projects"])).toBe(false);
    expect(asksOwnerToInstall(asked({ chat_only: false }), ["projects"])).toBe(false);
  });
});
