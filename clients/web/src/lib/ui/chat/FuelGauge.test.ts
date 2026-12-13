import { render } from "svelte/server";
import { describe, expect, it } from "vitest";
import FuelGauge from "./FuelGauge.svelte";

const gauge = (tokens: number, limit: number) =>
  render(FuelGauge, {
    props: { tokens, limit, heading: "Context", note: "Older messages are summarized when it's full." },
  }).body;

describe("FuelGauge", () => {
  it("shows how full the context is, in the app's own green below half, whatever accent its panel has", () => {
    const body = gauge(30000, 120000);
    expect(body).toContain("30k / 120k tokens");
    expect(body).toContain("Older messages are summarized when it's full.");
    expect(body).toMatch(/<span class="percent[^"]*" style="color: var\(--color-meter\)">25%<\/span>/);
  });

  it("fades from green to yellow and then to red as it fills", () => {
    expect(gauge(50000, 100000)).toContain('style="color: var(--color-meter)"');
    expect(gauge(62500, 100000)).toContain('style="color: color-mix(in oklab, #e5b931 50%, var(--color-meter))"');
    expect(gauge(87500, 100000)).toContain('style="color: color-mix(in oklab, #e5534b 50%, #e5b931)"');
    expect(gauge(100000, 100000)).toContain('style="color: color-mix(in oklab, #e5534b 100%, #e5b931)"');
  });

  it("shows a dash, not 0%, before it's known", () => {
    for (const body of [gauge(0, 0), gauge(0, 200000)]) {
      expect(body).toMatch(/<span class="percent[^"]*" style="[^"]*">–<\/span>/);
      expect(body).not.toContain("0%");
      expect(body).toContain('aria-label="Context not known yet"');
      expect(body).toContain("Not known until its first answer.");
    }
  });

  it("has a ring as full as the bar, which shows in its place where the status bar is narrow", () => {
    const circle = 2 * Math.PI * 6;
    const body = gauge(50000, 100000);
    expect(body).toContain('class="ring');
    expect(body).toContain(`stroke-dasharray="${0.5 * circle} ${circle}"`);
  });
});
