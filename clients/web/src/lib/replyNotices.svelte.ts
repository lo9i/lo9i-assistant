// Whether this browser shows a notification for replies that end while the page is behind (replyNotices.ts), on until
// turned off in Settings, and asking the browser for the permission once. Kept per browser; storage can be
// unavailable.
import { allowPopups } from "./agentDone.svelte";

const KEY = "lo9i.replyNotices";
const ASKED = "lo9i.replyNotices.asked";

class ReplyNoticeSetting {
  on = $state<boolean>(read(KEY) !== "off");

  set(on: boolean): void {
    this.on = on;
    write(KEY, on ? "on" : "off");
  }
}

export const replyNotices = new ReplyNoticeSetting();

/** Asks the browser to show notifications, during the user's first click or Enter in the app (Chrome asks only on a
 * gesture), once per browser: a prompt dismissed or denied isn't asked again; Settings' switch asks anew. */
export function askOnFirstGesture(target: Pick<Window, "addEventListener" | "removeEventListener">): () => void {
  const stop = () => {
    target.removeEventListener("click", onGesture);
    target.removeEventListener("keydown", onGesture);
  };
  const onGesture = (e: Event) => {
    if (e instanceof KeyboardEvent && e.key !== "Enter") return;
    stop();
    if (!replyNotices.on || read(ASKED) || !("Notification" in window) || Notification.permission !== "default") return;
    write(ASKED, "yes");
    void allowPopups();
  };
  target.addEventListener("click", onGesture);
  target.addEventListener("keydown", onGesture);
  return stop;
}

/** The page is behind: hidden, or its window not the one in front. */
export function behind(): boolean {
  return document.hidden || !document.hasFocus();
}

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Kept for this page only.
  }
}
