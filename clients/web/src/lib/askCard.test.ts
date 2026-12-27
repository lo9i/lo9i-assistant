import { describe, expect, it, vi } from "vitest";
import { askPage, CONTEXT, GONE, OFFER, offered } from "./askCard";

const PAGES = "http://localhost:8001";

describe("offered", () => {
  const frame = {} as Window;
  const from = (data: unknown, source: unknown = frame, origin = PAGES) =>
    offered({ data, source: source as Window, origin }, frame, PAGES);

  it("hears the page offer the card, and go away", () => {
    expect(from({ type: OFFER, about: " Lisbon " })).toEqual({ about: "Lisbon" });
    expect(from({ type: OFFER, about: 3 })).toEqual({ about: "" });
    expect(from({ type: GONE })).toBe("gone");
  });

  it("hears nothing else, nor anything from elsewhere", () => {
    expect(from({ type: "other" })).toBeNull();
    expect(from({ type: OFFER }, {})).toBeNull();
    expect(from({ type: OFFER }, frame, "http://evil:1")).toBeNull();
    expect(offered({ data: { type: OFFER }, source: null, origin: PAGES }, null, PAGES)).toBeNull();
  });
});

describe("askPage", () => {
  it("takes the page's answer with the same id, only from the page", async () => {
    const own = new EventTarget() as unknown as Window;
    const frame = { postMessage: vi.fn() } as unknown as Window;
    const asked = askPage(frame, PAGES, own, 1000);
    const { id } = (frame.postMessage as ReturnType<typeof vi.fn>).mock.calls[0][0] as { id: string };
    const send = (origin: string, source: unknown, data: unknown) =>
      own.dispatchEvent(Object.assign(new Event("message"), { origin, source, data }));
    send("http://evil:1", frame, { type: CONTEXT, id, context: "no" });
    send(PAGES, {}, { type: CONTEXT, id, context: "no" });
    send(PAGES, frame, { type: CONTEXT, id, context: "On HomeNet" });
    expect(await asked).toBe("On HomeNet");
  });

  it("asks without it when the page doesn't answer", async () => {
    vi.useFakeTimers();
    const asked = askPage({ postMessage: () => {} } as unknown as Window, "o", new EventTarget() as unknown as Window, 50);
    vi.advanceTimersByTime(60);
    expect(await asked).toBe("");
    vi.useRealTimers();
  });
});
