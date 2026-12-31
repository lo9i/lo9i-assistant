// What a Settings page tells the assistant it shows, with a question from its Ask card (docs/ask-card.md): each card on
// it says its own values, a line or two read as the question is asked, so it's what's on screen, the pick and the
// filters included, and nothing is loaded again. In English, as the rest of what the model gets.
//
// It goes to the model as the user's own words do, so a card tells only settings, names and counts: never a key, a
// token, a pairing code, a command or an address that may hold one, nor text others can write (a log's lines, an
// error, a description), which the assistant reads with its tools, as data.
import { onMount } from "svelte";

type Told = string | false | null | undefined;

const cards = new Set<() => Told>();

/** Has a card (or a page) say what it shows while it's there. Nothing said, or not loaded yet, is left out. Call
 * during component setup. */
export function showsOnAsk(tell: () => Told): void {
  onMount(() => {
    cards.add(tell);
    return () => cards.delete(tell);
  });
}

/** What the page `name` shows now. */
export function shownNow(name: string): string {
  const said = [...cards].map((tell) => tell()).filter(Boolean);
  return [`Settings → ${name}`, ...said].join("\n");
}

export const onOff = (on: boolean | undefined): string => (on ? "on" : "off");
/** The first `most` of `items`, saying how many are left out. */
export function some(items: string[], most = 40): string {
  const left = items.length - most;
  return items.length ? items.slice(0, most).join(", ") + (left > 0 ? ` and ${left} more` : "") : "none";
}
