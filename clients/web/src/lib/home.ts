// Home (core/home/): when each item is, its link, how much of a card shows, when the page was last updated, and the
// sections as the editor changes them.
import type { HomeItem, HomeSection } from "./api/types";
import { language, t } from "./i18n.svelte";
import { local } from "./jobs";

const DAY_MS = 24 * 60 * 60 * 1000;
/** The widest a card can be: the columns Home has room for at its widest (MAX_COLUMNS in core/home/model.py). */
export const MAX_COLUMNS = 4;
/** More items than this make a busy card: two columns wide, its list scrolling past about this many. */
export const BUSY_ITEMS = 5;
/** The Conversations card's id (CONVERSATIONS in core/home/sections.py): the app draws it live from the
 * conversations instead of from its result. */
export const CONVERSATIONS = "conversations";
// An address written in the subtitle, with the separator before it, for results built before items had a url.
const URL_IN_TEXT = /\s*(?:[·|,;-]\s*)?(https?:\/\/\S+)/g;

/** The day in `timezone` as YYYY-MM-DD, the format items' dates come in. */
export function dayOf(date: Date, timezone = Intl.DateTimeFormat().resolvedOptions().timeZone): string {
  return new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: timezone }).format(date);
}

/** When an item is, seen from `today`: "09:00", "Tomorrow 21:00", "Fri 24 Oct", or "" for an item without either. */
export function itemWhen(item: Pick<HomeItem, "date" | "time">, today: string): string {
  const time = item.time ?? "";
  const date = item.date ?? "";
  if (!date || date === today) return time || (date ? t("home.today") : "");
  const day = dayName(date, today);
  return time ? `${day} ${time}` : day;
}

function dayName(date: string, today: string): string {
  const days = Math.round((Date.parse(date) - Date.parse(today)) / DAY_MS);
  if (days === 1) return t("home.tomorrow");
  if (days === -1) return t("home.yesterday");
  // English as the app writes dates, the day before the month.
  const locale = language.locale === "en" ? "en-GB" : language.locale;
  return new Intl.DateTimeFormat(locale, { weekday: "short", day: "2-digit", month: "short", timeZone: "UTC" })
    .format(new Date(date))
    .replace(",", "");
}

/** The subtitle without the addresses written in it, and the item's address: its url, or the first one the
 * subtitle had; "" for none. */
export function linked(item: Pick<HomeItem, "subtitle" | "url">): { subtitle: string; url: string } {
  const found = [...item.subtitle.matchAll(URL_IN_TEXT)];
  const subtitle = item.subtitle.replace(URL_IN_TEXT, "").trim();
  return { subtitle, url: item.url || (found[0]?.[1] ?? "") };
}

/** A busy card is worth two columns where the page has them. */
export function isWide(items: unknown[]): boolean {
  return items.length > BUSY_ITEMS;
}

/** The columns a card spans where the page has them: the width the user gave it, or two for a busy one. */
export function cardColumns(section: Pick<HomeSection, "columns">, items: unknown[]): number {
  return section.columns || (isWide(items) ? 2 : 1);
}

/** A column's least width, as the grid's minmax (routes/home). */
const MIN_COLUMN = 320;

/** The columns a grid `width` pixels wide has room for, `gap` apart. Counted from its width: the tracks its style says
 * include the ones a card placed for a wider page still holds, so a page made narrower would never lose them. */
export function columnsThatFit(width: number, gap: number): number {
  return Math.max(1, Math.floor((width + gap) / (MIN_COLUMN + gap)));
}

/** How far a card's edge is pulled for it to take one more column, or one less: little, so it answers at once, and the
 * card by the page's right side, with hardly any room to pull, can grow too. */
const PULL = 12;

/** The columns a card of `from` columns takes with its right edge pulled `pulled` pixels (left when negative), in a grid
 * of `column`-pixel columns `gap` apart, with `available` of them: one as the pull starts, then one per column. */
export function pulledColumns(from: number, pulled: number, column: number, gap: number, available: number): number {
  const past = Math.abs(pulled) - PULL;
  const by = past < 0 ? 0 : 1 + Math.floor(past / (column + gap));
  return Math.max(1, Math.min(from + Math.sign(pulled) * by, available, MAX_COLUMNS));
}

/** Where a card goes in Home's masonry grid: its first column and how many it takes, its first row and how many it
 * takes (rows of one pixel, so a card's rows are its height). */
export type Placed = { column: number; span: number; row: number; rows: number };

/** Each card's place on a page `available` columns wide, `gap` pixels between cards, the cards in their saved order:
 * as many columns as it asks for (`spans`) that the page has, laid where its columns' cards end highest (the leftmost
 * of those), so it sits right under the card above it and no row is as tall as its tallest card. Cards follow the
 * saved order left to right as they fit; `heights` are their measured heights, 0 before they're measured. */
export function masonry(spans: number[], heights: number[], available: number, gap: number): Placed[] {
  const columns = Math.max(1, available);
  const ends: number[] = Array(columns).fill(0);
  return spans.map((asked, i) => {
    const span = Math.max(1, Math.min(asked, columns));
    const column = highest(ends, span);
    const top = Math.max(...ends.slice(column, column + span));
    const rows = Math.max(1, Math.ceil(heights[i] ?? 0));
    ends.fill(top + rows + gap, column, column + span);
    return { column: column + 1, span, row: top + 1, rows };
  });
}

/** Where a card goes in Home's order when it's dragged to `at` on the masonry grid (the column and row of its top-left
 * corner): before the id that lays it closest to there (its column first, then its row; null for the end), its place
 * now winning a tie, and the card it then sits right under (`after`) or above, for the page to mark. */
export function droppedAt(
  ids: string[],
  spans: number[],
  heights: number[],
  available: number,
  gap: number,
  dragged: string,
  at: { column: number; row: number },
): { before: string | null; mark: { id: string; after: boolean } | null } {
  const from = ids.indexOf(dragged);
  const others = ids.map((_, i) => i).filter((i) => i !== from);
  const column = Math.max(1, Math.min(at.column, available - Math.min(spans[from] ?? 1, available) + 1));
  const tries = [from, ...others.map((_, k) => k).filter((k) => k !== from), others.length];
  let best = { k: from, placed: [] as Placed[], score: Infinity };
  for (const k of tries) {
    const order = [...others.slice(0, k), from, ...others.slice(k)];
    const placed = masonry(
      order.map((i) => spans[i]),
      order.map((i) => heights[i] ?? 0),
      available,
      gap,
    );
    const score = Math.abs(placed[k].column - column) * 1e6 + Math.abs(placed[k].row - at.row);
    if (score < best.score) best = { k, placed, score };
  }
  const order = [...others.slice(0, best.k), from, ...others.slice(best.k)];
  return {
    before: ids[others[best.k]] ?? null,
    mark: neighbour(
      order.map((i) => ids[i]),
      best.placed,
      best.k,
    ),
  };
}

/** The card right above the `k`th in its columns, or else right below it. */
function neighbour(ids: string[], placed: Placed[], k: number): { id: string; after: boolean } | null {
  const card = placed[k];
  const beside = placed
    .map((p, j) => ({ p, id: ids[j] }))
    .filter(({ p }, j) => j !== k && p.column < card.column + card.span && card.column < p.column + p.span);
  const above = beside.filter(({ p }) => p.row < card.row).sort((a, b) => b.p.row - a.p.row)[0];
  if (above) return { id: above.id, after: true };
  const below = beside.filter(({ p }) => p.row > card.row).sort((a, b) => a.p.row - b.p.row)[0];
  return below ? { id: below.id, after: false } : null;
}

/** The first of the `span` columns where the cards placed end highest, the leftmost of those. */
function highest(ends: number[], span: number): number {
  let best = 0;
  let bestTop = Infinity;
  for (let column = 0; column + span <= ends.length; column++) {
    const top = Math.max(...ends.slice(column, column + span));
    if (top < bestTop) [best, bestTop] = [column, top];
  }
  return best;
}

/** "Updated 10:32" today, "Updated Wed 21 Oct 18:05" before; "" before the first refresh. */
export function updatedLabel(at: string, now: Date, timezone = Intl.DateTimeFormat().resolvedOptions().timeZone): string {
  if (!at) return "";
  const shown = local(at, timezone);
  const sameDay = dayOf(new Date(at), timezone) === dayOf(now, timezone);
  return t("home.updated", { when: sameDay ? shown.slice(-5) : shown });
}

/** The sections with `edited` in place of the one with its id, or added at the end when it's new (no id yet). */
export function withSection(sections: HomeSection[], edited: HomeSection): HomeSection[] {
  if (!edited.id) return [...sections, edited];
  return sections.map((s) => (s.id === edited.id ? edited : s));
}

export function withoutSection(sections: HomeSection[], id: string): HomeSection[] {
  return sections.filter((s) => s.id !== id);
}

/** The card built by code with that `id` (the Conversations card, the Open loops card) added at the end, titled
 * `title`, unless Home has it. The daemon gives it its own text. */
export function withCoded(sections: HomeSection[], id: string, title: string): HomeSection[] {
  if (sections.some((s) => s.id === id)) return sections;
  return [...sections, { id, title, prompt: title, plugins: [], columns: 0, collapsed: false, use_model: false, coded: true }];
}

/** The section with its card `columns` wide. */
export function withColumns(sections: HomeSection[], id: string, columns: number): HomeSection[] {
  return sections.map((s) => (s.id === id ? { ...s, columns } : s));
}

/** The section with its card folded down to its header, or whole again. */
export function withCollapsed(sections: HomeSection[], id: string, collapsed: boolean): HomeSection[] {
  return sections.map((s) => (s.id === id ? { ...s, collapsed } : s));
}

/** The section moved one place up (-1) or down (1); unchanged at either end. */
export function moved(sections: HomeSection[], id: string, by: -1 | 1): HomeSection[] {
  const from = sections.findIndex((s) => s.id === id);
  const to = from + by;
  if (from < 0 || to < 0 || to >= sections.length) return sections;
  const result = [...sections];
  [result[from], result[to]] = [result[to], result[from]];
  return result;
}

/** The section dragged before the one with id `before` (to the end for null); unchanged for one that isn't there. */
export function movedBefore(sections: HomeSection[], id: string, before: string | null): HomeSection[] {
  const section = sections.find((s) => s.id === id);
  if (!section || before === id) return sections;
  const rest = sections.filter((s) => s !== section);
  const at = before === null ? rest.length : rest.findIndex((s) => s.id === before);
  if (at < 0) return sections;
  return [...rest.slice(0, at), section, ...rest.slice(at)];
}

type Visibility = Pick<Document, "visibilityState" | "addEventListener" | "removeEventListener">;

/** Calls `shown` when the page is visible (now, and each time it shows again) and `hidden` when it stops being,
 * including when the returned function stops following it. */
export function whileVisible(doc: Visibility, shown: () => void, hidden: () => void): () => void {
  let visible = false;
  const follow = (): void => {
    const now = doc.visibilityState === "visible";
    if (now === visible) return;
    visible = now;
    (now ? shown : hidden)();
  };
  follow();
  doc.addEventListener("visibilitychange", follow);
  return () => {
    doc.removeEventListener("visibilitychange", follow);
    if (visible) hidden();
  };
}
