// What a plugin's page and the web app around it say to each other for the Ask card (docs/ask-card.md): the page's side is
// src/lo9i/daemon/page_assets/ask-card.js, the app's ui/pages/AskPanel.svelte. The card is the web app's own, so the
// page's scripts can't type or send for the user; they only say what the page shows.
import type { ApprovalRequest } from "./api/types";

/** Page → the web app: it can be asked about; `about` names what it shows now, in a few words. */
export const OFFER = "lo9i:ask-card:offer";
/** Page → the web app: it's going away, and what loads next may not have the card. */
export const GONE = "lo9i:ask-card:gone";
/** The web app → page: what does the page show now? Page → the web app: that, with the same id. */
export const CONTEXT = "lo9i:ask-card:context";

/** How long the card waits for the page to say what it shows before asking without it. */
export const CONTEXT_WAIT_MS = 1500;

// The most of `about` the header shows.
const MAX_ABOUT = 120;

type Listening = Pick<Window, "addEventListener" | "removeEventListener">;
type FromPage = Pick<MessageEvent, "origin" | "source" | "data">;

/** What a message from the page's frame (`frame`, its window, at `origin`) says of the card: `{ about }` when it offers
 * it, "gone" when it goes away; null for anything else or from anywhere else. */
export function offered(event: FromPage, frame: MessageEventSource | null | undefined, origin: string): { about: string } | "gone" | null {
  const data = event.data as { type?: string; about?: unknown } | null;
  if (!frame || event.source !== frame || event.origin !== origin) return null;
  if (data?.type === GONE) return "gone";
  if (data?.type !== OFFER) return null;
  return { about: typeof data.about === "string" ? data.about.trim().slice(0, MAX_ABOUT) : "" };
}

/** What the page (`frame`, at `origin`) says it shows; "" when it doesn't answer within `waitMs`. */
export function askPage(frame: Window, origin: string, own: Listening, waitMs = CONTEXT_WAIT_MS): Promise<string> {
  const id = crypto.randomUUID();
  return new Promise((resolve) => {
    const done = (context: string) => {
      clearTimeout(timer);
      own.removeEventListener("message", heard);
      resolve(context);
    };
    const heard = (event: MessageEvent) => {
      const data = event.data as { type?: string; id?: string; context?: unknown } | null;
      if (event.source !== frame || event.origin !== origin || data?.type !== CONTEXT || data.id !== id) return;
      done(typeof data.context === "string" ? data.context : "");
    };
    const timer = setTimeout(() => done(""), waitMs);
    own.addEventListener("message", heard);
    frame.postMessage({ type: CONTEXT, id }, origin);
  });
}

/** Whether the card asks it itself: an approval, a question or a server's form. Installing a plugin or setting one up
 * needs more room, so the card points to the conversation. */
export function asksHere(request: ApprovalRequest): boolean {
  return request.kind !== "plugin" && request.kind !== "plugin_setup";
}
