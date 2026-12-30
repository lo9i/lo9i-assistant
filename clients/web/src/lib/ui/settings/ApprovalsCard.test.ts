import { render } from "svelte/server";
import { describe, expect, it, vi } from "vitest";
import ApprovalsCard from "./ApprovalsCard.svelte";

const base = {
  created_at: "2026-12-14T10:00:00+00:00",
  command: "",
  reason: "it runs a command",
  tainted: false,
  responded_at: "",
  responded_on: "",
  note: "",
};

const approvals = [
  {
    ...base,
    id: "a1",
    source: { kind: "conversation", id: "u:abc", title: "Fix the build", thread_id: "u:abc" },
    tool: "bash",
    summary: "bash: command: rm -rf build",
    sent_to: ["web"],
    status: "denied",
    responded_on: "web",
  },
  {
    ...base,
    id: "a2",
    source: { kind: "job", id: "nightly", title: "nightly", thread_id: "" },
    tool: "send_email",
    summary: "send_email",
    sent_to: ["telegram"],
    status: "approved",
    responded_on: "telegram",
  },
  {
    ...base,
    id: "a3",
    source: { kind: "conversation", id: "u:inbox", title: "Inbox", thread_id: "u:inbox" },
    tool: "bash",
    summary: "ls",
    sent_to: ["cli"],
    status: "auto_approved",
  },
];

vi.mock("$lib/settingsCards.svelte", () => ({ useSettingsCards: () => ({ collapsed: () => false, waiting: false }) }));
vi.mock("$lib/daemon.svelte", () => ({
  useDaemon: () => ({ client: {}, chats: { inboxId: "u:inbox" }, notices: {} }),
  resource: () => ({ data: approvals }),
}));

describe("ApprovalsCard", () => {
  it("lists each approval with where it came from, what it asked, where it showed and its answer", () => {
    const { body } = render(ApprovalsCard);
    for (const text of ["Fix the build", "rm -rf build", "nightly", "telegram", "Rejected", "Approved", "job"]) {
      expect(body).toContain(text);
    }
  });

  it("marks only a rejection red and links only conversations Chat can show", () => {
    const { body } = render(ApprovalsCard);
    expect(body.match(/pill--danger/g)?.length).toBe(1);
    expect(body.match(/class="link[ "]/g)?.length).toBe(1);
  });
});
