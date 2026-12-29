// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import SCRIPT from "../../../../src/lo9i/daemon/page_assets/ask-card.js?raw";
import { CONTEXT, OFFER } from "./askCard";

type Offer = (asked: { about?: string | (() => string); getContext?: () => unknown }) => void;

// The script listens for as long as its page lives; each test is a page of its own.
const page = { life: new AbortController() };
afterEach(() => {
  page.life.abort();
  page.life = new AbortController();
  vi.unstubAllGlobals();
});

// The script the daemon serves to pages, as a framed page runs it: what it tells the app, and the app's question.
function framed() {
  const app = { postMessage: vi.fn() };
  vi.stubGlobal("parent", app);
  const { signal } = page.life;
  const listen = window.addEventListener.bind(window);
  vi.stubGlobal("addEventListener", (type: string, heard: EventListener) => listen(type, heard, { signal }));
  new Function(SCRIPT)();
  const { offerAsk } = (window as unknown as { lo9i: { offerAsk: Offer } }).lo9i;
  const told = () => app.postMessage.mock.calls.map(([message]) => message as Record<string, unknown>);
  const origin = app.postMessage;
  const ask = async (id: string) => {
    const to = origin.mock.calls[0][1] as string;
    window.dispatchEvent(Object.assign(new Event("message"), { source: app, origin: to, data: { type: CONTEXT, id } }));
    await vi.waitFor(() => expect(told().some((m) => m.id === id)).toBe(true));
    return told().find((m) => m.id === id)?.context;
  };
  return { offerAsk, told, ask };
}

it("names what's shown again when htmx draws another, once each", () => {
  const { offerAsk, told } = framed();
  let picked = "pi";
  offerAsk({ about: () => picked });
  document.dispatchEvent(new Event("htmx:afterSettle"));
  picked = "nas";
  document.dispatchEvent(new Event("htmx:afterSettle"));
  expect(told()).toEqual([
    { type: OFFER, about: "pi" },
    { type: OFFER, about: "nas" },
  ]);
});

it("takes a fetch's answer as what the page shows, and only the name when it failed", async () => {
  const { offerAsk, ask } = framed();
  let answer = new Response("Host pi: up 3 days");
  offerAsk({ about: "pi", getContext: () => Promise.resolve(answer) });
  expect(await ask("1")).toBe("Host pi: up 3 days");
  answer = new Response("Traceback", { status: 500 });
  expect(await ask("2")).toBe("The page shows pi.");
});
