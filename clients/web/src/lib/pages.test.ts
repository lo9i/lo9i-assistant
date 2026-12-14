import { describe, expect, it } from "vitest";
import { HAND_TO_AGENT, handToAgentAsked, pageHref, pageUrl, themeMessage } from "./pages";

describe("pageUrl", () => {
  it("opens the page at a place on it, never outside it", () => {
    const local = { protocol: "http:", hostname: "127.0.0.1", port: "8765" };
    expect(pageUrl("watchlist", local, "dark", "titles/12")).toBe("http://127.0.0.1:8766/watchlist/titles/12?theme=dark");
    expect(pageUrl("watchlist", local, undefined, "titles/a b")).toBe("http://127.0.0.1:8766/watchlist/");
    expect(pageUrl("watchlist", local, undefined, "../hosts")).toBe("http://127.0.0.1:8766/watchlist/");
    expect(pageUrl("watchlist", local, undefined, "titles/../../x")).toBe("http://127.0.0.1:8766/watchlist/");
    expect(pageUrl("watchlist", local, undefined, "//evil.example")).toBe("http://127.0.0.1:8766/watchlist/");
    expect(pageHref("/app/pages/watchlist", "titles/12")).toBe("/app/pages/watchlist?path=titles%2F12");
    expect(pageHref("/app/pages/watchlist")).toBe("/app/pages/watchlist");
  });

  it("is on the next port, local or over HTTPS", () => {
    expect(pageUrl("expenses", { protocol: "http:", hostname: "127.0.0.1", port: "8765" })).toBe("http://127.0.0.1:8766/expenses/");
    expect(pageUrl("expenses", { protocol: "https:", hostname: "board.ts.net", port: "" })).toBe("https://board.ts.net:444/expenses/");
  });

  it("tells the page the app's theme in its address, and in a message when it changes", () => {
    const local = { protocol: "http:", hostname: "127.0.0.1", port: "8765" };
    expect(pageUrl("hosts", local, "light")).toBe("http://127.0.0.1:8766/hosts/?theme=light");
    expect(themeMessage("dark")).toEqual({ type: "lo9i:theme", theme: "dark" });
  });

  it("tells the page the app's language in its address", () => {
    const local = { protocol: "http:", hostname: "127.0.0.1", port: "8765" };
    expect(pageUrl("wifi-radar", local, "dark", "", "es")).toBe("http://127.0.0.1:8766/wifi-radar/?theme=dark&lang=es");
    expect(pageUrl("wifi-radar", local, undefined, "", "en")).toBe("http://127.0.0.1:8766/wifi-radar/?lang=en");
  });
});

describe("handToAgentAsked", () => {
  const frame = {} as MessageEventSource;
  const origin = "http://127.0.0.1:8766";
  const asked = (data: unknown, from = { origin, source: frame }) => handToAgentAsked({ ...from, data }, frame, origin);

  it("takes an agent's command and an absolute folder from the page's own frame", () => {
    expect(asked({ type: HAND_TO_AGENT, command: "claude", folder: "/Users/me/app" })).toEqual({
      command: "claude",
      folder: "/Users/me/app",
    });
    expect(asked({ type: HAND_TO_AGENT, command: "claude", folder: "~/app" })).toEqual({ command: "claude", folder: "~/app" });
  });

  it("ignores other windows, origins, messages and values", () => {
    const ok = { type: HAND_TO_AGENT, command: "claude", folder: "/app" };
    expect(asked(ok, { origin, source: {} as MessageEventSource })).toBeNull();
    expect(asked(ok, { origin: "http://evil.example", source: frame })).toBeNull();
    expect(handToAgentAsked({ origin, source: frame, data: ok }, null, origin)).toBeNull();
    expect(asked({ ...ok, type: "lo9i:theme" })).toBeNull();
    expect(asked({ ...ok, folder: "app" })).toBeNull();
    expect(asked({ ...ok, folder: 3 })).toBeNull();
    expect(asked({ ...ok, command: "../x" })).toBeNull();
    expect(asked(null)).toBeNull();
  });
});
