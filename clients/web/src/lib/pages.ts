// MCP servers' web pages are served by the daemon on the web app's port plus this
// (src/lo9i/daemon/pages.py), a different origin, so their scripts can't call the API as the user.
import type { CardLayout } from "./card";
import { MAX_COLUMNS } from "./home";
import { inEveryLanguage, t, type Locale } from "./i18n.svelte";
import type { ResolvedTheme } from "./theme.svelte";

export const PAGES_PORT_OFFSET = 1;

type Location = { protocol: string; hostname: string; port: string };

/** The origin pages are served from, seen from the web app at `location`. */
export function pagesOrigin(location: Location): string {
  const port = Number(location.port || (location.protocol === "https:" ? 443 : 80)) + PAGES_PORT_OFFSET;
  const host = location.hostname.includes(":") ? `[${location.hostname}]` : location.hostname;
  return `${location.protocol}//${host}:${port}`;
}

// A place on a page, as the daemon checks a Home item's page_path (src/lo9i/core/home/model.py).
const PAGE_PATH = /^[A-Za-z0-9][A-Za-z0-9_\-./]{0,199}$/;

/** Where a server's page is, seen from the web app at `location`, with the app's theme and language when given: a
 * page can't read the app's, so they're told in its address (?theme=dark&lang=es), and a theme change after by
 * `themeMessage`. `path` is a place on the page (a Home item's `page_path`, like titles/12); one that would leave the
 * page is ignored. */
export function pageUrl(name: string, location: Location, theme?: ResolvedTheme, path = "", lang?: Locale): string {
  const params = new URLSearchParams();
  if (theme) params.set("theme", theme);
  if (lang) params.set("lang", lang);
  const query = params.size ? `?${params}` : "";
  const place = PAGE_PATH.test(path) && !path.split("/").includes("..") ? path.split("/").map(encodeURIComponent).join("/") : "";
  return `${pagesOrigin(location)}/${encodeURIComponent(name)}/${place}${query}`;
}

/** The web app's address of a server's page, opened at `path` when given (`pageUrl`). */
export function pageHref(base: string, path = ""): string {
  return path ? `${base}?path=${encodeURIComponent(path)}` : base;
}

/** What the page's frame is sent when the app's theme changes (`/_lo9i/theme.js` in the page applies it). */
export function themeMessage(theme: ResolvedTheme): { type: "lo9i:theme"; theme: ResolvedTheme } {
  return { type: "lo9i:theme", theme };
}

/** Page → the web app around it: open a new conversation handed to a coding agent (its `command`, like claude) in
 * `folder`, as `/claude <folder>` would. Without a `ticket` nothing runs until the user writes there, so a page's
 * scripts can only open one, never ask the agent anything. With one (the projects page's ticket), the app asks the
 * user first in its own dialog (ui/pages/WorkOnTicket.svelte), which a page can't draw or press, and only then sends
 * the agent the brief it writes itself (`ticketBrief`): the ticket's fields as background, never the page's words
 * as instructions. A pull request's `feedback` the user just pressed for in the page (`Press`) isn't asked about. */
export const HAND_TO_AGENT = "lo9i:hand-to-agent";

/** A tracker's ticket a page asks the agent to work on: its key (#12, APP-7), title, link and text, written by
 * others, so data. */
export type Ticket = { tracker: string; key: string; title: string; url: string; text: string };

/** With `feedback`, the ticket is a pull request and its text the review comments, failing checks and conflicts to address: the
 * brief asks for that, and the app goes on in the conversation that already works on it. */
export type HandToAgent = { command: string; folder: string; ticket?: Ticket; feedback?: true };

// The most of a ticket's text the brief carries; a page cuts it there.
export const TICKET_TEXT_MAX = 20000;

/** What a message from the page's frame (`frame`, its window, at `origin`) asks for with HAND_TO_AGENT: an agent's
 * command, an absolute folder and maybe a ticket; null for anything else or from anywhere else, a ticket that
 * isn't one included. */
export function handToAgentAsked(
  event: Pick<MessageEvent, "origin" | "source" | "data">,
  frame: MessageEventSource | null | undefined,
  origin: string,
): HandToAgent | null {
  const data = event.data as { type?: string; command?: unknown; folder?: unknown; ticket?: unknown; feedback?: unknown } | null;
  if (!frame || event.source !== frame || event.origin !== origin || data?.type !== HAND_TO_AGENT) return null;
  const { command, folder } = data;
  if (typeof command !== "string" || !/^[a-z][a-z0-9-]{0,39}$/.test(command)) return null;
  if (typeof folder !== "string" || folder.length > 4096 || !/^(\/|~\/|~$)/.test(folder)) return null;
  if (data.ticket === undefined) return { command, folder };
  const ticket = ticketOf(data.ticket);
  if (!ticket) return null;
  return data.feedback === true ? { command, folder, ticket, feedback: true } : { command, folder, ticket };
}

function ticketOf(value: unknown): Ticket | null {
  const given = (value ?? {}) as Record<string, unknown>;
  // One line each but the text, so a title can't start a paragraph of its own in the brief.
  const text = (key: string, most: number, required = true, lines = false): string | null => {
    const found = given[key];
    if (typeof found !== "string" || found.length > most || (required && !found.trim())) return null;
    return lines ? found.trim() : found.replace(/\s+/g, " ").trim();
  };
  const [tracker, key, title, url, body] = [
    text("tracker", 40),
    text("key", 100),
    text("title", 500),
    text("url", 2000, false),
    text("text", TICKET_TEXT_MAX, false, true),
  ];
  if (tracker === null || key === null || title === null || url === null || body === null) return null;
  if (url && !/^https:\/\/[^\s]+$/.test(url)) return null;
  return { tracker, key, title, url, text: body };
}

/** The first lines of a ticket's text, for the dialog: at most `lines` of them and `most` characters. */
export function ticketPreview(text: string, lines = 6, most = 600): string {
  const first = text.split("\n").slice(0, lines).join("\n").trim();
  return first.length > most ? `${first.slice(0, most).trimEnd()}…` : first;
}

type Words = (
  key: "pagesPage.ticketBrief" | "pagesPage.feedbackBrief" | "pagesPage.ticketBackground",
  values: Record<string, string>,
) => string;

/** Text written by others as a block of a brief, its fence longer than any in it, so it can't end the block. */
export function fenced(text: string): string {
  const fence = "`".repeat(Math.max(3, ...[...text.matchAll(/`+/g)].map((m) => m[0].length + 1)));
  return `${fence}text\n${text}\n${fence}`;
}

/** What the agent is sent for a ticket, in the app's words (`words`, i18n's t): what to do, and the ticket below it
 * as background written by others, fenced so its text can't end the block. With `feedback`, what to do is address the
 * review comments, failing checks and conflicts of the pull request it is. */
export function ticketBrief(ticket: Ticket, words: Words, feedback = false): string {
  const head = words(feedback ? "pagesPage.feedbackBrief" : "pagesPage.ticketBrief", {
    tracker: ticket.tracker,
    key: ticket.key,
    title: ticket.title,
  });
  const parts = [head, ticket.url, words("pagesPage.ticketBackground", { tracker: ticket.tracker })];
  if (ticket.text) parts.push(fenced(ticket.text));
  return parts.filter(Boolean).join("\n\n");
}

// How a pull request's brief started before it asked about conflicts too: conversations keep those sent then.
const FORMER_FEEDBACK = [
  "Address the review comments and failing checks of {tracker} pull request {key}: {title}",
  "Resuelve los comentarios de revisión y los checks que fallan del pull request {key} de {tracker}: {title}",
];
const BRIEF_HEADS = [
  ...inEveryLanguage("pagesPage.ticketBrief").map((head) => ({ title: "pagesPage.ticketTitle" as const, line: headLine(head) })),
  ...[...inEveryLanguage("pagesPage.feedbackBrief"), ...FORMER_FEEDBACK].map((head) => ({
    title: "pagesPage.feedbackTitle" as const,
    line: headLine(head),
  })),
];

/** Matches a brief's first line, written from the first of `head`'s, and takes its tracker and key. */
function headLine(head: string): RegExp {
  const [first] = head.split("\n");
  const literal = first.replace(/[.*+?^$()|[\]\\]/g, "\\$&");
  const line = literal.replace("{tracker}", "(?<tracker>.+?)").replace("{key}", "(?<key>\\S+)").replace("{title}", ".*");
  return new RegExp(`^${line}$`);
}

/** What a message says in one line when it's a brief `ticketBrief` wrote, in whichever language ("Address PR
 * owner/repo#12"), in the language shown; null for any other message. Read from its text, which is all a conversation
 * keeps of it: its first line, and the note that what follows is background. */
export function briefTitle(sent: string): string | null {
  // One sent as a form (the message box's way) is kept with the form's line endings.
  const text = sent.replaceAll("\r\n", "\n");
  const [first] = text.split("\n", 1);
  for (const { title, line } of BRIEF_HEADS) {
    const { tracker, key } = line.exec(first)?.groups ?? {};
    if (key && saysBackground(text, tracker)) return t(title, { key });
  }
  return null;
}

function saysBackground(text: string, tracker: string): boolean {
  return inEveryLanguage("pagesPage.ticketBackground").some((note) => text.includes(`\n\n${note.replace("{tracker}", () => tracker)}`));
}

/** Page → the web app around it: the user pressed the button whose HAND_TO_AGENT comes next, once the page has read what
 * goes with it. */
export const PRESSED = "lo9i:pressed";
// How long what was pressed for may take to come: the page reads it from GitHub first.
const PRESS_LASTS_MS = 60_000;

/** The user's press in the page's frame, which its scripts can't make up: the browser itself says whether the user
 * just acted there (`active`, navigator.userActivation, which a click in a frame sets for the window around it too).
 * It's good for one ask. */
export class Press {
  private at: number | null = null;

  /** Notes a PRESSED message from the page's frame (`frame`, its window, at `origin`); false for any other message. */
  heard(
    event: Pick<MessageEvent, "origin" | "source" | "data">,
    frame: MessageEventSource | null | undefined,
    origin: string,
    active: boolean,
    now = Date.now(),
  ): boolean {
    const data = event.data as { type?: string } | null;
    if (!frame || event.source !== frame || event.origin !== origin || data?.type !== PRESSED) return false;
    if (active) this.at = now;
    return true;
  }

  /** Whether the user pressed for what's asked now; the press is used up. */
  take(now = Date.now()): boolean {
    const pressed = this.at !== null && now - this.at < PRESS_LASTS_MS;
    this.at = null;
    return pressed;
  }
}

/** Page → the web app around it: how the agent's work on these `links` (pull requests it addresses) goes. The app
 * answers the frame alone with the same type and `states`, by link; those nothing was asked for are left out. */
export const WORK_STATES = "lo9i:work-states";
/** Page → the web app around it: open the conversation that works on `link`. */
export const OPEN_WORK = "lo9i:open-work";

const MOST_LINKS = 100;
const isLink = (value: unknown): value is string => typeof value === "string" && value.length <= 2000 && /^https:\/\/\S+$/.test(value);

/** What a message from the page's frame (`frame`, its window, at `origin`) asks for with WORK_STATES (`links`) or
 * OPEN_WORK (`open`); null for anything else or from anywhere else. */
export function workAsked(
  event: Pick<MessageEvent, "origin" | "source" | "data">,
  frame: MessageEventSource | null | undefined,
  origin: string,
): { links: string[] } | { open: string } | null {
  const data = event.data as { type?: string; links?: unknown; link?: unknown } | null;
  if (!frame || event.source !== frame || event.origin !== origin) return null;
  if (data?.type === OPEN_WORK) return isLink(data.link) ? { open: data.link } : null;
  if (data?.type !== WORK_STATES || !Array.isArray(data.links)) return null;
  return { links: data.links.filter(isLink).slice(0, MOST_LINKS) };
}

/** What the frame is sent back for WORK_STATES. */
export function workStates(found: { link: string; status: string; at: string }[]): {
  type: typeof WORK_STATES;
  states: Record<string, { status: string; at: string }>;
} {
  return { type: WORK_STATES, states: Object.fromEntries(found.map(({ link, status, at }) => [link, { status, at }])) };
}

/** Page → the web app around it: let the user pick a folder in the daemon's computer's home folder, in the tree the
 * folder panel shows (ui/chat/folder/FolderPicker.svelte), opening at `start` when given (`~/projects`). The app answers the frame alone
 * with FOLDER_PICKED: the same `id` and the folder's full path, or null when the user cancelled. */
export const PICK_FOLDER = "lo9i:pick-folder";
export const FOLDER_PICKED = "lo9i:folder-picked";

export type FolderPick = { id: string; start: string | null };

/** What a message from the page's frame (`frame`, its window, at `origin`) asks for with PICK_FOLDER: its id and the
 * folder to start at (a full path or one from ~), null when it gives none; null for anything else or from anywhere
 * else. */
export function folderPickAsked(
  event: Pick<MessageEvent, "origin" | "source" | "data">,
  frame: MessageEventSource | null | undefined,
  origin: string,
): FolderPick | null {
  const data = event.data as { type?: string; id?: unknown; start?: unknown } | null;
  if (!frame || event.source !== frame || event.origin !== origin || data?.type !== PICK_FOLDER) return null;
  const { id, start } = data;
  if (typeof id !== "string" || !/^[\w-]{1,100}$/.test(id)) return null;
  if (start === undefined || start === null || start === "") return { id, start: null };
  if (typeof start !== "string" || start.length > 4096 || !/^(\/|~\/|~$)/.test(start)) return null;
  return { id, start };
}

/** What the frame is sent back: the folder picked for the request `id`, or null. */
export function folderPicked(id: string, folder: string | null): { type: typeof FOLDER_PICKED; id: string; folder: string | null } {
  return { type: FOLDER_PICKED, id, folder };
}

/** Page → the web app around it: show a folder of the user's in the folder panel, its tree and its editor, over the page
 * (ui/pages/FolderPanel.svelte, docs/page-folder.md). The page's scripts can only open it: what's in it is the app's. */
export const OPEN_FOLDER = "lo9i:open-folder";

/** The folder's full path, or from ~, and a file in it to open, relative to it. */
export type FolderAsked = { folder: string; path: string | null };

/** What a message from the page's frame (`frame`, its window, at `origin`) asks for with OPEN_FOLDER; null for anything
 * else or from anywhere else. */
export function openFolderAsked(
  event: Pick<MessageEvent, "origin" | "source" | "data">,
  frame: MessageEventSource | null | undefined,
  origin: string,
): FolderAsked | null {
  const data = event.data as { type?: string; folder?: unknown; path?: unknown } | null;
  if (!frame || event.source !== frame || event.origin !== origin || data?.type !== OPEN_FOLDER) return null;
  const { folder, path } = data;
  if (typeof folder !== "string" || folder.length > 4096 || !/^(\/|~\/|~$)/.test(folder)) return null;
  if (path === undefined || path === null || path === "") return { folder, path: null };
  if (typeof path !== "string" || path.length > 4096 || path.startsWith("/") || path.split("/").includes("..")) return null;
  return { folder, path };
}

/** Page → the web app around it: whether it has changes the user hasn't saved (the image editor's). Going to
 * another of the app's pages takes the frame away without the browser asking the page, so the app asks the user. */
export const UNSAVED = "lo9i:unsaved";

/** What a message from the page's frame (`frame`, its window, at `origin`) says with UNSAVED; null for anything else or
 * from anywhere else. */
export function unsavedSaid(
  event: Pick<MessageEvent, "origin" | "source" | "data">,
  frame: MessageEventSource | null | undefined,
  origin: string,
): boolean | null {
  const data = event.data as { type?: string; unsaved?: unknown } | null;
  if (!frame || event.source !== frame || event.origin !== origin || data?.type !== UNSAVED) return null;
  return typeof data.unsaved === "boolean" ? data.unsaved : null;
}

/** Page → the web app around it: which of the items it lists in the sidebar it shows (docs/page-items.md), by the `id`
 * its plugin gave it; null for none. */
export const ITEM = "lo9i:item";

/** What a message from the page's frame (`frame`, its window, at `origin`) says with ITEM; undefined for anything else or
 * from anywhere else. */
export function itemSaid(
  event: Pick<MessageEvent, "origin" | "source" | "data">,
  frame: MessageEventSource | null | undefined,
  origin: string,
): string | null | undefined {
  const data = event.data as { type?: string; id?: unknown } | null;
  if (!frame || event.source !== frame || event.origin !== origin || data?.type !== ITEM) return undefined;
  if (data.id === null) return null;
  return typeof data.id === "string" && data.id.length <= 200 ? data.id : undefined;
}

/** Page → the web app around it: its cards as the user laid them out (docs/page-cards.md; the page's side is
 * src/lo9i/daemon/page_assets/card.js). The app answers the frame alone with the same type, the same `key` and `cards`,
 * null while the page has its own layout. */
export const LOAD_CARDS = "lo9i:cards:load";
/** Page → the web app around it: the user moved, resized or folded one; `cards` are all of them, in order. */
export const SAVE_CARDS = "lo9i:cards:save";
/** Page → the web app around it: back to the page's own layout. The app asks the user first, and answers the frame
 * alone with the same once it's done. */
export const RESET_CARDS = "lo9i:cards:reset";

export type CardsAsked = { load: string } | { save: string; cards: CardLayout[] } | { reset: string };

// As the daemon checks them (src/lo9i/core/mcp/page_cards.py).
const CARD_NAME = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
const MOST_CARDS = 100;
const MOST_COLUMNS = 24;

/** What a message from the page's frame (`frame`, its window, at `origin`) asks for with LOAD_CARDS, SAVE_CARDS or
 * RESET_CARDS; null for anything else or from anywhere else, cards that aren't ones included. */
export function cardsAsked(
  event: Pick<MessageEvent, "origin" | "source" | "data">,
  frame: MessageEventSource | null | undefined,
  origin: string,
): CardsAsked | null {
  const data = event.data as { type?: string; key?: unknown; cards?: unknown } | null;
  if (!frame || event.source !== frame || event.origin !== origin) return null;
  const key = data?.key;
  if (typeof key !== "string" || !CARD_NAME.test(key)) return null;
  if (data?.type === LOAD_CARDS) return { load: key };
  if (data?.type === RESET_CARDS) return { reset: key };
  if (data?.type !== SAVE_CARDS || !Array.isArray(data.cards) || data.cards.length > MOST_CARDS) return null;
  const cards = data.cards.map(cardOf);
  return cards.every((card) => card !== null) ? { save: key, cards } : null;
}

function cardOf(value: unknown): CardLayout | null {
  const { id, columns, collapsed = false, column = 0, of_columns = 0 } = (value ?? {}) as Record<string, unknown>;
  if (typeof id !== "string" || !CARD_NAME.test(id)) return null;
  if (typeof columns !== "number" || !Number.isInteger(columns) || columns < 0 || columns > MAX_COLUMNS) return null;
  if (typeof collapsed !== "boolean" || !isColumn(column) || !isColumn(of_columns)) return null;
  return { id, columns, collapsed, column, of_columns };
}

function isColumn(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 && value <= MOST_COLUMNS;
}
