// Home's Open loops card (core/home/loops.py): what's still to do or waiting, but bills due, which the Expenses card
// shows.
import type { HomePage, OpenLoop } from "./api/types";

/** The Open loops card's id (LOOPS in core/home/sections.py): the app draws it live from the loops instead of from
 * its result. */
export const LOOPS = "loops";
/** The kind of the loops left out (BILL_DUE in core/home/loops.py). */
export const BILL_DUE = "bill due";

/** The open ones but bills: those with a due day first, the soonest first, then the rest as given (newest first). */
export function homeLoops(loops: readonly OpenLoop[]): OpenLoop[] {
  const listed = loops.filter((l) => (l.status ?? "open") === "open" && l.kind !== BILL_DUE);
  const dated = listed.filter((l) => l.due).sort((a, b) => (a.due ?? "").localeCompare(b.due ?? ""));
  return [...dated, ...listed.filter((l) => !l.due)];
}

/** How many open loops a new conversation's empty page offers as suggestions. */
export const SUGGESTED_LOOPS = 4;

/** The open loops a new conversation suggests working on, as Home lists them (due first, then newest), at most
 * `SUGGESTED_LOOPS`. */
export function suggestedLoops(loops: readonly OpenLoop[]): { id: string; text: string }[] {
  return homeLoops(loops)
    .slice(0, SUGGESTED_LOOPS)
    .map((l) => ({ id: l.id, text: l.text }));
}

/** What a new conversation suggests from Home's other cards (those the assistant builds from the plugins: Calendar,
 * Expenses, Watchlist...): each one's first item from its last result, with the card's title. */
export function suggestedCards(home: HomePage | undefined): { card: string; text: string }[] {
  return (home?.cards ?? [])
    .filter((c) => !c.section.coded && c.result?.status === "ok" && c.result.items.length)
    .map((c) => {
      const item = c.result!.items[0];
      return { card: c.section.title, text: item.subtitle ? `${item.title} — ${item.subtitle}` : item.title };
    });
}
