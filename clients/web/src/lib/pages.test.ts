import { afterEach, describe, expect, it } from "vitest";
import { language, t } from "./i18n.svelte";
import {
  briefTitle,
  FOLDER_PICKED,
  folderPickAsked,
  folderPicked,
  HAND_TO_AGENT,
  Press,
  PRESSED,
  handToAgentAsked,
  ITEM,
  itemSaid,
  pageHref,
  OPEN_FOLDER,
  openFolderAsked,
  PICK_FOLDER,
  pageUrl,
  themeMessage,
  ticketBrief,
  ticketPreview,
  UNSAVED,
  unsavedSaid,
  workAsked,
  workStates,
} from "./pages";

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

  const ticket = {
    tracker: "GitHub",
    key: "#12",
    title: "Fix\n\nthe  login",
    url: "https://github.com/me/app/issues/12",
    text: "Steps\n1. go",
  };

  it("takes a ticket, its one-line fields on one line", () => {
    const got = asked({ type: HAND_TO_AGENT, command: "claude", folder: "/app", ticket });
    expect(got?.ticket).toEqual({ ...ticket, title: "Fix the login" });
  });

  it("takes a pull request's feedback to address, only with its ticket", () => {
    const ok = { type: HAND_TO_AGENT, command: "claude", folder: "/app" };
    expect(asked({ ...ok, ticket, feedback: true })?.feedback).toBe(true);
    expect(asked({ ...ok, ticket, feedback: "yes" })).not.toHaveProperty("feedback");
    expect(asked({ ...ok, feedback: true })).toEqual({ command: "claude", folder: "/app" });
  });

  it("refuses the whole ask for a ticket that isn't one", () => {
    const ok = { type: HAND_TO_AGENT, command: "claude", folder: "/app" };
    expect(asked({ ...ok, ticket: { ...ticket, url: "javascript:alert(1)" } })).toBeNull();
    expect(asked({ ...ok, ticket: { ...ticket, title: " " } })).toBeNull();
    expect(asked({ ...ok, ticket: { ...ticket, text: "x".repeat(20001) } })).toBeNull();
    expect(asked({ ...ok, ticket: "#12" })).toBeNull();
  });
});

describe("workAsked", () => {
  const frame = {} as MessageEventSource;
  const origin = "http://127.0.0.1:8766";
  const asked = (data: unknown, source = frame) => workAsked({ origin, source, data }, frame, origin);
  const pr = "https://github.com/me/app/pull/9";

  it("takes the pull requests asked about, and the one to open, from the page's own frame", () => {
    expect(asked({ type: "lo9i:work-states", links: [pr, "javascript:x", 3] })).toEqual({ links: [pr] });
    expect(asked({ type: "lo9i:open-work", link: pr })).toEqual({ open: pr });
    expect(asked({ type: "lo9i:open-work", link: "/x" })).toBeNull();
    expect(asked({ type: "lo9i:work-states", links: pr })).toBeNull();
    expect(asked({ type: "lo9i:work-states", links: [pr] }, {} as MessageEventSource)).toBeNull();
  });

  it("answers by link", () => {
    const states = { [pr]: { status: "done", at: "2026-12-26T23:58:00+00:00" } };
    expect(workStates([{ link: pr, ...states[pr] }])).toEqual({ type: "lo9i:work-states", states });
  });
});

describe("Press", () => {
  const frame = {} as MessageEventSource;
  const origin = "http://127.0.0.1:8766";
  const pressed = { origin, source: frame, data: { type: PRESSED } };

  it("is good for one ask, for a while", () => {
    const press = new Press();
    expect(press.take(0)).toBe(false);
    expect(press.heard(pressed, frame, origin, true, 0)).toBe(true);
    expect([press.take(5000), press.take(5000)]).toEqual([true, false]);
    press.heard(pressed, frame, origin, true, 0);
    expect(press.take(60_000)).toBe(false);
  });

  it("doesn't count when the user did nothing, or from anywhere else", () => {
    const press = new Press();
    expect(press.heard(pressed, frame, origin, false, 0)).toBe(true);
    expect(press.heard({ ...pressed, origin: "http://evil.example" }, frame, origin, true, 0)).toBe(false);
    expect(press.heard({ ...pressed, source: {} as MessageEventSource }, frame, origin, true, 0)).toBe(false);
    expect(press.heard({ ...pressed, data: { type: HAND_TO_AGENT } }, frame, origin, true, 0)).toBe(false);
    expect(press.take(1)).toBe(false);
  });
});

describe("ticketBrief", () => {
  const words = (key: string, values: Record<string, string>) => `${key}:${Object.values(values).join("|")}`;
  const ticket = { tracker: "Jira", key: "APP-7", title: "Crash", url: "https://x.atlassian.net/browse/APP-7", text: "Do ```this```" };

  it("says what to do, then the ticket as background, fenced past any fence in its text", () => {
    expect(ticketBrief(ticket, words)).toBe(
      "pagesPage.ticketBrief:Jira|APP-7|Crash\n\nhttps://x.atlassian.net/browse/APP-7\n\npagesPage.ticketBackground:Jira\n\n````text\nDo ```this```\n````",
    );
    expect(ticketBrief({ ...ticket, url: "", text: "" }, words)).toBe(
      "pagesPage.ticketBrief:Jira|APP-7|Crash\n\npagesPage.ticketBackground:Jira",
    );
  });

  it("asks to address a pull request's feedback", () => {
    expect(ticketBrief(ticket, words, true)).toMatch(/^pagesPage\.feedbackBrief:Jira\|APP-7\|Crash\n/);
  });

  it("previews the first lines", () => {
    expect(ticketPreview("a\nb\nc", 2)).toBe("a\nb");
    expect(ticketPreview("abcdef", 6, 3)).toBe("abc…");
  });
});

describe("folderPickAsked", () => {
  const frame = {} as MessageEventSource;
  const origin = "http://127.0.0.1:8766";
  const asked = (data: unknown, from = { origin, source: frame }) => folderPickAsked({ ...from, data }, frame, origin);

  it("takes an id and a folder to start at from the page's own frame", () => {
    expect(asked({ type: PICK_FOLDER, id: "pick-1", start: "~/projects" })).toEqual({ id: "pick-1", start: "~/projects" });
    expect(asked({ type: PICK_FOLDER, id: "pick-2", start: "/Users/me" })).toEqual({ id: "pick-2", start: "/Users/me" });
    expect(asked({ type: PICK_FOLDER, id: "pick-3" })).toEqual({ id: "pick-3", start: null });
  });

  it("ignores other windows, origins, messages and values", () => {
    const ok = { type: PICK_FOLDER, id: "pick-1", start: "~/projects" };
    expect(asked(ok, { origin, source: {} as MessageEventSource })).toBeNull();
    expect(asked(ok, { origin: "http://evil.example", source: frame })).toBeNull();
    expect(folderPickAsked({ origin, source: frame, data: ok }, null, origin)).toBeNull();
    expect(asked({ ...ok, type: HAND_TO_AGENT })).toBeNull();
    expect(asked({ ...ok, id: 3 })).toBeNull();
    expect(asked({ ...ok, id: "a b" })).toBeNull();
    expect(asked({ ...ok, start: "projects" })).toBeNull();
    expect(asked({ ...ok, start: 3 })).toBeNull();
    expect(asked(null)).toBeNull();
  });

  it("answers with the request's id and the folder, or null when cancelled", () => {
    expect(folderPicked("pick-1", "/Users/me/app")).toEqual({ type: FOLDER_PICKED, id: "pick-1", folder: "/Users/me/app" });
    expect(folderPicked("pick-1", null)).toEqual({ type: FOLDER_PICKED, id: "pick-1", folder: null });
  });
});

describe("openFolderAsked", () => {
  const frame = {} as MessageEventSource;
  const origin = "http://127.0.0.1:8766";
  const asked = (data: unknown, from = { origin, source: frame }) => openFolderAsked({ ...from, data }, frame, origin);

  it("takes a full path, and a file in it, from the page's own frame", () => {
    expect(asked({ type: OPEN_FOLDER, folder: "/Users/me/app" })).toEqual({ folder: "/Users/me/app", path: null });
    expect(asked({ type: OPEN_FOLDER, folder: "~/app", path: "src/a.py" })).toEqual({ folder: "~/app", path: "src/a.py" });
  });

  it("ignores other windows, origins, messages and values", () => {
    const ok = { type: OPEN_FOLDER, folder: "/Users/me/app" };
    expect(asked(ok, { origin, source: {} as MessageEventSource })).toBeNull();
    expect(asked(ok, { origin: "http://evil.example", source: frame })).toBeNull();
    for (const wrong of [{ type: PICK_FOLDER }, { folder: "app" }, { folder: 3 }, { path: "/etc/hosts" }, { path: "../x" }, { path: 3 }]) {
      expect(asked({ ...ok, ...wrong })).toBeNull();
    }
    expect(asked(null)).toBeNull();
  });
});

describe("unsavedSaid", () => {
  const frame = {} as MessageEventSource;
  const origin = "http://127.0.0.1:8766";
  const said = (data: unknown, from = { origin, source: frame }) => unsavedSaid({ ...from, data }, frame, origin);

  it("takes only a yes or no from the page's own frame", () => {
    expect(said({ type: UNSAVED, unsaved: true })).toBe(true);
    expect(said({ type: UNSAVED, unsaved: false })).toBe(false);
    expect(said({ type: UNSAVED, unsaved: "yes" })).toBeNull();
    expect(said({ type: PICK_FOLDER, unsaved: true })).toBeNull();
    expect(said({ type: UNSAVED, unsaved: true }, { origin: "http://evil.example", source: frame })).toBeNull();
    expect(said({ type: UNSAVED, unsaved: true }, { origin, source: {} as MessageEventSource })).toBeNull();
  });
});

describe("itemSaid", () => {
  const frame = {} as MessageEventSource;
  const origin = "http://127.0.0.1:8766";
  const said = (data: unknown, from = { origin, source: frame }) => itemSaid({ ...from, data }, frame, origin);

  it("takes the item the page's own frame shows, or none", () => {
    expect(said({ type: ITEM, id: "pi" })).toBe("pi");
    expect(said({ type: ITEM, id: null })).toBeNull();
    expect(said({ type: ITEM, id: 3 })).toBeUndefined();
    expect(said({ type: ITEM, id: "x".repeat(201) })).toBeUndefined();
    expect(said({ type: UNSAVED, id: "pi" })).toBeUndefined();
    expect(said({ type: ITEM, id: "pi" }, { origin: "http://evil.example", source: frame })).toBeUndefined();
    expect(said({ type: ITEM, id: "pi" }, { origin, source: {} as MessageEventSource })).toBeUndefined();
  });
});

describe("briefTitle", () => {
  const ticket = { tracker: "GitHub", key: "me/app#12", title: "fix: a: b", url: "https://github.com/me/app/pull/12", text: "Text" };
  afterEach(() => language.use("en"));

  it("says a brief in one line, in the language shown, whichever it was written in", () => {
    for (const written of ["en", "es"] as const) {
      language.use(written);
      const [work, address] = [ticketBrief(ticket, t), ticketBrief({ ...ticket, text: "" }, t, true)];
      language.use("en");
      expect([briefTitle(work), briefTitle(address)]).toEqual(["Work on ticket me/app#12", "Address PR me/app#12"]);
      language.use("es");
      expect([briefTitle(work), briefTitle(address)]).toEqual(["Trabajar en el ticket me/app#12", "Resolver PR me/app#12"]);
    }
  });

  it("knows those sent before they asked about conflicts", () => {
    const now = ticketBrief(ticket, t, true);
    const former = now.replace("review comments, failing checks and merge conflicts", "review comments and failing checks");
    expect(former).not.toBe(now);
    expect(briefTitle(former)).toBe("Address PR me/app#12");
  });

  it("knows one kept with a form's line endings", () => {
    expect(briefTitle(ticketBrief(ticket, t).replaceAll("\n", "\r\n"))).toBe("Work on ticket me/app#12");
  });

  it("leaves what the user writes as it is", () => {
    expect(briefTitle("Work on GitHub me/app#12: fix it")).toBeNull();
    expect(briefTitle("")).toBeNull();
    expect(briefTitle(`Look at this:\n${ticketBrief(ticket, t)}`)).toBeNull();
  });
});
