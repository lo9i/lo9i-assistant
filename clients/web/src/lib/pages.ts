// MCP servers' web pages are served by the daemon on the web app's port plus this
// (src/lo9i/daemon/pages.py), a different origin, so their scripts can't call the API as the user.
import type { Locale } from "./i18n.svelte";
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

/** What the page's frame is sent when the app's theme changes (the extras' pages' theme.js applies it). */
export function themeMessage(theme: ResolvedTheme): { type: "lo9i:theme"; theme: ResolvedTheme } {
  return { type: "lo9i:theme", theme };
}

/** Page → the web app around it: open a new conversation handed to a coding agent (its `command`, like claude) in
 * `folder`, as `/claude <folder>` would. Nothing runs until the user writes there, so a page's scripts can only open
 * one, never ask the agent anything. */
export const HAND_TO_AGENT = "lo9i:hand-to-agent";

export type HandToAgent = { command: string; folder: string };

/** What a message from the page's frame (`frame`, its window, at `origin`) asks for with HAND_TO_AGENT: an agent's
 * command and an absolute folder; null for anything else or from anywhere else. */
export function handToAgentAsked(
  event: Pick<MessageEvent, "origin" | "source" | "data">,
  frame: MessageEventSource | null | undefined,
  origin: string,
): HandToAgent | null {
  const data = event.data as { type?: string; command?: unknown; folder?: unknown } | null;
  if (!frame || event.source !== frame || event.origin !== origin || data?.type !== HAND_TO_AGENT) return null;
  const { command, folder } = data;
  if (typeof command !== "string" || !/^[a-z][a-z0-9-]{0,39}$/.test(command)) return null;
  if (typeof folder !== "string" || folder.length > 4096 || !/^(\/|~\/|~$)/.test(folder)) return null;
  return { command, folder };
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
