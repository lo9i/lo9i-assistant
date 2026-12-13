// Whether this browser shows a notification for replies and questions in conversations the user isn't looking at (replyNotices.ts), on until
// turned off in Settings, and the browser's permission for them, followed so the app can offer to ask for it while
// it's undecided (NotificationsBar.svelte). Kept per browser; storage can be unavailable.
import { notificationsBarShown, type Permission } from "./replyNotices";

const KEY = "lo9i.replyNotices";
const ASKED = "lo9i.replyNotices.asked";

class ReplyNoticeSetting {
  on = $state<boolean>(read(KEY) !== "off");
  permission = $state<Permission>(current());

  set(on: boolean): void {
    this.on = on;
    write(KEY, on ? "on" : "off");
  }

  /** The bar offering to enable notifications shows: on here, and the browser not asked yet or the prompt dismissed. */
  get barShown(): boolean {
    return notificationsBarShown(this.on, this.permission);
  }

  /** Asks the browser; call it right in a click or key handler, since Chrome shows its prompt only during a gesture. */
  ask(): void {
    if (!("Notification" in window)) return;
    void Notification.requestPermission().then(() => this.seen());
  }

  /** Reads the permission again: after a prompt, or a change in the browser's settings. */
  seen(): void {
    this.permission = current();
  }
}

export const replyNotices = new ReplyNoticeSetting();

/** Follows the permission (changed in the browser's settings too) and asks for it once, during the user's first click
 * or Enter in the app. Returns what stops it. */
export function followPermission(target: Window): () => void {
  const seen = () => replyNotices.seen();
  target.addEventListener("focus", seen);
  void watchPermission(seen);
  const stopAsking = askOnFirstGesture(target);
  return () => {
    target.removeEventListener("focus", seen);
    stopAsking();
  };
}

/** Asks during the user's first click or Enter, once per browser. Only a prompt answered counts as asked: one Chrome
 * quieted or the user dismissed leaves the permission undecided, and the bar offers it again. */
function askOnFirstGesture(target: Pick<Window, "addEventListener" | "removeEventListener">): () => void {
  const stop = () => {
    target.removeEventListener("click", onGesture, true);
    target.removeEventListener("keydown", onGesture, true);
  };
  const onGesture = (e: Event) => {
    if (e instanceof KeyboardEvent && e.key !== "Enter") return;
    stop();
    if (!replyNotices.on || read(ASKED) || current() !== "default") return;
    // Called here, not after an await, so it runs within the gesture.
    void Notification.requestPermission().then((answer) => {
      if (answer !== "default") write(ASKED, "yes");
      replyNotices.seen();
    });
  };
  // Capturing, so a handler that stops the event from bubbling (a dialog's, the composer's Enter) doesn't hide it.
  target.addEventListener("click", onGesture, true);
  target.addEventListener("keydown", onGesture, true);
  return stop;
}

async function watchPermission(seen: () => void): Promise<void> {
  try {
    const status = await navigator.permissions.query({ name: "notifications" });
    status.onchange = seen;
  } catch {
    // Read again on focus only.
  }
}

function current(): Permission {
  return typeof window !== "undefined" && "Notification" in window ? Notification.permission : "unsupported";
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
