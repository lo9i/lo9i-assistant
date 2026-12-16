import { createRawSnippet } from "svelte";
import { render } from "svelte/server";
import { describe, expect, it } from "vitest";
import AgentStatus from "./AgentStatus.svelte";

const handoff = { server: "claude-code", command: "claude", name: "Claude Code", folder: "/repo" };

describe("AgentStatus", () => {
  it("names the agent, and its folder on hover, with no buttons", () => {
    const { body } = render(AgentStatus, { props: { handoff } });
    expect(body).toMatch(/<span class="name[^"]*">Claude Code<\/span>/);
    expect(body).toContain('title="Claude Code in /repo"');
    expect(body).not.toContain("<button");
    expect(body).not.toContain("Interrupt");
  });

  it("shows its context after its name", () => {
    const children = createRawSnippet(() => ({ render: () => "<span>fuel</span>" }));
    const { body } = render(AgentStatus, { props: { handoff, children } });
    const name = body.indexOf("Claude Code</span>");
    expect(name).toBeLessThan(body.indexOf("fuel"));
  });
});

describe("AgentStatus while its agent works", () => {
  it("says beside its name for how long, so the bar names it once", () => {
    const { body } = render(AgentStatus, { props: { handoff, since: "2026-10-09T10:00:00Z" } });
    // Svelte marks its blocks with comments, which may come between them.
    expect(body).toMatch(/Claude Code<\/span>\s*(<!--[^>]*-->)*<span class="working[^"]*">[^<]+<\/span>/);
    expect(body).not.toContain("is working");
    expect(body).toContain("lucide-loader-circle");
    expect(body).not.toContain("lucide-bot");
  });

  it("shows only its name while it waits", () => {
    const { body } = render(AgentStatus, { props: { handoff } });
    expect(body).not.toContain("is working");
    expect(body).toContain("lucide-bot");
  });
});
