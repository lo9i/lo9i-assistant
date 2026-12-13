import { createRawSnippet } from "svelte";
import { render } from "svelte/server";
import { describe, expect, it, vi } from "vitest";
import type { Stats } from "$lib/conversationStats";
import ChatFooter from "./ChatFooter.svelte";

vi.mock("$lib/daemon.svelte", () => ({
  resource: () => ({ data: { model: "claude-opus-5-5", name: "Opus 5.5", main: true }, error: null }),
  useDaemon: () => ({ client: {}, notices: {} }),
}));

const stats: Stats = {
  messages: 8,
  model_calls: 6,
  input_tokens: 380000,
  cache_read_tokens: 300000,
  output_tokens: 9000,
  tool_calls: 13,
  started_at: "2026-12-13T08:00:00Z",
};
const fuel = { tokens: 39000, limit: 100000, heading: "Claude Code's context", note: "As it last said." };
const folder = { open: false, title: "Show the folder", ontoggle: () => {} };

describe("ChatFooter", () => {
  it("lays out the stats, a model only named, the Files button and the context at the end, in that order", () => {
    const { body } = render(ChatFooter, {
      props: { stats, elapsed: "42 min", model: { name: "claude-opus-5.5", title: "The model it runs on" }, folder, fuel },
    });
    expect(body).toContain("status-bar");
    expect(body).not.toMatch(/status-bar[^"]*compact/);
    const order = ["8 messages · 389k tokens · 13 tools · 42 min", 'class="model', 'aria-label="Files"', "39%"];
    const places = order.map((text) => body.indexOf(text));
    expect(places.every((place) => place >= 0)).toBe(true);
    expect([...places].sort((a, b) => a - b)).toEqual(places);
    expect(body).not.toContain('aria-haspopup="listbox"');
  });

  it("gives the model a menu where the caller lets it be picked", () => {
    const { body } = render(ChatFooter, {
      props: { stats, model: { pick: { threadId: "t1", running: false } }, folder, fuel },
    });
    expect(body).toContain('aria-haspopup="listbox"');
    expect(body).toContain("Opus 5.5");
    expect(body).not.toContain('class="model');
  });

  it("shows the agent in the model's place, with the Files button it's given", () => {
    const agent = createRawSnippet((files: () => unknown) => ({
      render: () => `<span class="handed">Claude Code ${typeof files === "function" ? "with files" : ""}</span>`,
    }));
    const { body } = render(ChatFooter, {
      props: { stats, model: { pick: { threadId: "t1", running: false } }, agent, folder, fuel },
    });
    expect(body).toContain("Claude Code with files");
    expect(body).not.toContain('aria-haspopup="listbox"');
  });

  it("leaves out what isn't given: the stats and the context while they load, and the Files button", () => {
    const { body } = render(ChatFooter, { props: { stats: null, fuel: null } });
    expect(body).toContain("status-bar");
    expect(body).not.toContain("messages");
    expect(body).not.toContain("fuel");
    expect(body).not.toContain("Files");
  });
});
