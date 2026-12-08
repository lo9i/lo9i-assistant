// The Ask card plugins' pages show (routes/ask-card, framed by the page's src/lo9i/daemon/page_assets/ask-card.js;
// docs/ask-card.md). The card is the web app's own page, so the plugin page's scripts can't type or send for the user;
// they only answer what the page shows when the card asks, and are told its height.
import type { RunEvent } from "./api/types";

/** Card → page: its height, so the page sizes its frame. */
export const SIZE = "lo9i:ask-card:size";
/** Card → page: what does the page show now? Page → card: that, with the same id. */
export const CONTEXT = "lo9i:ask-card:context";
/** Card → the web app around the page: open this conversation. */
export const OPEN_CONVERSATION = "lo9i:open-conversation";

/** How long the card waits for the page to say what it shows before asking without it. */
export const CONTEXT_WAIT_MS = 1500;

type Listening = Pick<Window, "addEventListener" | "removeEventListener">;

/** What the page (`parent`, at `origin`) says it shows; "" when it doesn't answer within `waitMs`. */
export function askPage(parent: Window, origin: string, own: Listening, waitMs = CONTEXT_WAIT_MS): Promise<string> {
  const id = crypto.randomUUID();
  return new Promise((resolve) => {
    const done = (context: string) => {
      clearTimeout(timer);
      own.removeEventListener("message", heard);
      resolve(context);
    };
    const heard = (event: MessageEvent) => {
      const data = event.data as { type?: string; id?: string; context?: unknown } | null;
      if (event.source !== parent || event.origin !== origin || data?.type !== CONTEXT || data.id !== id) return;
      done(typeof data.context === "string" ? data.context : "");
    };
    const timer = setTimeout(() => done(""), waitMs);
    own.addEventListener("message", heard);
    parent.postMessage({ type: CONTEXT, id }, origin);
  });
}

/** The conversation a message asks the web app to open: only from the web app's own documents (the card). */
export function conversationToOpen(event: Pick<MessageEvent, "origin" | "data">, ownOrigin: string): string | null {
  const data = event.data as { type?: string; threadId?: unknown } | null;
  if (event.origin !== ownOrigin || data?.type !== OPEN_CONVERSATION || typeof data.threadId !== "string") return null;
  return data.threadId || null;
}

/** Where the card's answer is: `working` while the assistant thinks, `tool` while it uses one, `waiting` for the
 * user's answer (an approval, a question), which the card leaves to the conversation. */
export type AnswerState = {
  text: string;
  status: "idle" | "working" | "tool" | "waiting" | "done" | "error";
  error: string;
};

export const NO_ANSWER: AnswerState = { text: "", status: "idle", error: "" };

/** The answer after `event`. Subagents' tool calls (`within`) don't change it. */
export function answered(state: AnswerState, event: RunEvent): AnswerState {
  switch (event.type) {
    case "TextDelta":
      return { ...state, text: state.text + event.text, status: "working" };
    case "ToolStarted":
      return event.within ? state : { ...state, status: "tool" };
    case "ToolFinished":
      return event.within ? state : { ...state, status: "working" };
    case "ApprovalRequired":
      return { ...state, status: "waiting" };
    case "Error":
      return { ...state, status: "error", error: event.message };
    case "Done":
    case "Cancelled":
      return { ...state, status: state.status === "waiting" ? "waiting" : "done" };
    default:
      return state;
  }
}
