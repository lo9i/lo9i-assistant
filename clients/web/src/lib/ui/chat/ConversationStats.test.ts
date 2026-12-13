import { render } from "svelte/server";
import { describe, expect, it } from "vitest";
import type { ConversationStats as Stats } from "$lib/api/types";
import ConversationStats from "./ConversationStats.svelte";

const stats: Stats = {
  thread_id: "t1",
  messages: 4,
  model_calls: 3,
  input_tokens: 4000,
  cache_read_tokens: 2500,
  output_tokens: 200,
  tool_calls: 2,
  context_tokens: 0,
  context_limit: 150000,
  context_agent: "",
  started_at: "2026-10-23T08:00:00Z",
};

describe("ConversationStats", () => {
  it("shows the conversation's line, with its figures in a card on hover", () => {
    const { body } = render(ConversationStats, { props: { stats } });
    expect(body).toContain("4 messages · 4.2k tokens · 2 tools");
    expect(body).not.toContain("title=");
    expect(body).toContain('role="tooltip"');
    expect(body).toMatch(/From the cache<\/span>\s*<span class="value[^"]*">2,500(<!--[^>]*-->)*<span class="note[^"]*">63%<\/span>/);
  });

  it("shows a conversation with no messages yet", () => {
    const empty = { ...stats, messages: 0, input_tokens: 0, cache_read_tokens: 0, output_tokens: 0, tool_calls: 0 };
    expect(render(ConversationStats, { props: { stats: empty } }).body).toContain("0 messages");
  });

  it("adds how long it's been at it after the others, and in the card's time", () => {
    const { body } = render(ConversationStats, { props: { stats, elapsed: "5 min" } });
    expect(body).toContain("4 messages · 4.2k tokens · 2 tools · 5 min");
    expect(body).toMatch(/Working time<\/span>\s*<span class="value[^"]*">5 min/);
    expect(body).toContain("lucide-clock");
    expect(render(ConversationStats, { props: { stats } }).body).not.toContain("lucide-clock");
  });
});

describe("ConversationStats with little room", () => {
  it("has its figures with icons for their words, shown in the line's place where the status bar is narrow", () => {
    const { body } = render(ConversationStats, { props: { stats } });
    expect(body).toContain("lucide-mail");
    expect(body).toContain("lucide-coins");
    expect(body).toContain("lucide-wrench");
    expect(body).toMatch(/lucide-wrench[\s\S]*?<\/svg>(<!---->)?2</);
  });
});
