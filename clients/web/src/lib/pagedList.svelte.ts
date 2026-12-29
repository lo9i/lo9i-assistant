// A list the daemon sends a page at a time (files, notifications, conversations), loaded as it's scrolled to its end.
import { DaemonUnavailableError } from "./api/errors";
import type { Page } from "./api/types";
import { describe } from "./notices";

/** How many items a page brings as the list is scrolled. */
export const PAGE_SIZE = 50;
/** The most the daemon sends in one page, for loading again what was shown. */
export const PAGE_MAX = 200;

export class PagedList<T> {
  items = $state.raw<T[]>([]);
  /** Whether the first page came. */
  loaded = $state(false);
  loading = $state(false);
  /** Whether the daemon has nothing after the items. */
  done = $state(false);
  error = $state<string | null>(null);
  // The next page was asked for while the list was loading from its start: loaded after that.
  private wanted = false;
  private filling = false;
  // A page that failed stops loading more until the list is loaded again, so a daemon that can't be reached
  // isn't asked again and again.
  private stopped = false;
  private latest = 0;
  // Something in it changed while a load was on its way: loaded again after it.
  private again = false;

  constructor(
    private readonly load: (page: Page) => Promise<T[]>,
    private readonly key: (item: T) => string,
    private readonly size = PAGE_SIZE,
  ) {}

  /** The first page again: what the list shows changed (a search). */
  restart = (): Promise<void> => {
    this.wanted = false;
    return this.fill(this.size);
  };

  /** From the start again, as many as it shows, so it keeps its place: something in it changed. */
  reload = (): Promise<void> => this.fill(Math.max(this.size, this.items.length));

  /** Loads again because something in it changed: while a load is on its way, once more after it, however many changes
   * come meanwhile, so changes that keep coming never supersede every load. */
  refresh = (): void => {
    if (this.loading) this.again = true;
    else void this.reload();
  };

  /** The next page, one however often it's asked for while it loads, unless there's no more. A page never brings the
   * next by itself: only the user reaching the end again does. */
  more = async (): Promise<void> => {
    if (this.filling) this.wanted = true;
    if (!this.loaded || this.loading || this.done || this.stopped) return;
    const call = this.latest;
    this.loading = true;
    try {
      const page = await this.load({ offset: this.items.length, limit: this.size });
      if (call !== this.latest) return;
      this.show([...this.items, ...page], page.length < this.size);
    } catch (e) {
      if (call === this.latest) this.fail(e);
    } finally {
      if (call === this.latest) this.loading = false;
    }
    this.settled(call);
  };

  /** The items from the start, `wanted` of them or all there are, in pages of at most PAGE_MAX, shown at once.
   * Only the newest load's answer is kept, so a slow earlier one can't overwrite it. */
  private async fill(wanted: number): Promise<void> {
    const call = ++this.latest;
    this.again = false;
    this.loading = this.filling = true;
    try {
      const items = await this.from(0, wanted);
      if (call !== this.latest) return;
      this.stopped = false;
      this.show(items, items.length < wanted);
      this.loaded = true;
    } catch (e) {
      if (call === this.latest) this.fail(e);
    } finally {
      if (call === this.latest) this.loading = this.filling = false;
    }
    this.settled(call);
  }

  private async from(offset: number, wanted: number): Promise<T[]> {
    const limit = Math.min(wanted, PAGE_MAX);
    const page = await this.load({ offset, limit });
    return page.length < limit || wanted === limit ? page : [...page, ...(await this.from(offset + limit, wanted - limit))];
  }

  /** Each item once: one that came again in the next page (the list grew at its start meanwhile) is shown where
   * it came first. */
  private show(items: T[], done: boolean): void {
    const keys = new Set<string>();
    this.items = items.filter((item) => {
      const key = this.key(item);
      if (keys.has(key)) return false;
      keys.add(key);
      return true;
    });
    this.done = done;
    this.error = null;
  }

  /** A daemon that can't be reached isn't this list's error: the app says so for every page (ConnectionBanner), the
   * items stay, and the list is loaded again once it's back. */
  private fail(e: unknown): void {
    this.stopped = true;
    if (!(e instanceof DaemonUnavailableError)) this.error = describe(e);
  }

  /** After a load: again if something changed meanwhile; else the next page if it was asked for meanwhile. */
  private settled(call: number): void {
    if (call !== this.latest) return;
    if (this.again) void this.reload();
    else if (this.wanted) {
      this.wanted = false;
      void this.more();
    }
  }
}
