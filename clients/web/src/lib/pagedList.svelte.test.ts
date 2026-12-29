import { describe, expect, it, vi } from "vitest";
import { DaemonUnavailableError } from "./api/errors";
import type { Page } from "./api/types";
import { PAGE_MAX, PagedList } from "./pagedList.svelte";

/** A daemon listing `total` numbered items, newest first, a page at a time. */
function daemon(total: number) {
  let items = Array.from({ length: total }, (_, i) => `item ${i}`);
  const load = vi.fn(async ({ offset, limit }: Page) => items.slice(offset, offset + limit));
  return { load, prepend: (item: string) => (items = [item, ...items]) };
}

const paged = (load: (page: Page) => Promise<string[]>, size = 2) => new PagedList(load, (item: string) => item, size);

describe("PagedList", () => {
  it("loads the first page, then the next ones as the end comes in sight, until there are no more", async () => {
    const { load } = daemon(5);
    const list = paged(load);
    await list.restart();
    expect(list.items).toEqual(["item 0", "item 1"]);
    expect([list.loaded, list.done]).toEqual([true, false]);
    await list.more();
    await list.more();
    expect(list.items).toHaveLength(5);
    expect(list.done).toBe(true);
    await list.more();
    expect(load).toHaveBeenCalledTimes(3);
  });

  it("loads one page however often it's asked for while it comes, and none by itself after it", async () => {
    const { load } = daemon(9);
    const list = paged(load);
    await list.restart();
    await Promise.all([list.more(), list.more(), list.more()]);
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(list.items).toHaveLength(4);
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("loads the next page after loading again from the start, when it was asked for meanwhile", async () => {
    const list = paged(daemon(9).load);
    await list.restart();
    const again = list.reload();
    void list.more();
    void list.more();
    await again;
    await vi.waitFor(() => expect(list.items).toHaveLength(4));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(list.items).toHaveLength(4);
  });

  it("loads again from the start as many as it showed, in pages the daemon allows", async () => {
    const { load, prepend } = daemon(PAGE_MAX + 150);
    const list = paged(load, 100);
    await list.restart();
    for (let i = 0; i < 2; i++) await list.more();
    prepend("new");
    load.mockClear();
    await list.reload();
    expect(list.items[0]).toBe("new");
    expect(list.items).toHaveLength(300);
    expect(load.mock.calls.map(([page]) => page)).toEqual([
      { offset: 0, limit: PAGE_MAX },
      { offset: PAGE_MAX, limit: 100 },
    ]);
  });

  it("starts over from one page when what it lists changes", async () => {
    const { load } = daemon(9);
    const list = paged(load);
    await list.restart();
    await list.more();
    await list.restart();
    expect(list.items).toEqual(["item 0", "item 1"]);
  });

  it("shows an item that came again in the next page once, where it came first", async () => {
    const { load, prepend } = daemon(4);
    const list = paged(load);
    await list.restart();
    prepend("new");
    await list.more();
    expect(list.items).toEqual(["item 0", "item 1", "item 2"]);
  });

  it("keeps only the newest load's answer", async () => {
    let answer: (items: string[]) => void = () => {};
    const load = vi
      .fn<(page: Page) => Promise<string[]>>()
      .mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)))
      .mockResolvedValueOnce(["fresh"]);
    const list = paged(load);
    const slow = list.restart();
    await list.restart();
    answer(["stale", "older"]);
    await slow;
    expect(list.items).toEqual(["fresh"]);
  });

  it("refreshes once more after the load on its way, however many changes came meanwhile, never superseding it", async () => {
    const answers: ((items: string[]) => void)[] = [];
    const list = paged(() => new Promise((resolve) => answers.push(resolve)));
    void list.restart();
    for (let i = 0; i < 5; i++) list.refresh();
    expect(answers).toHaveLength(1);
    answers[0](["first"]);
    await vi.waitFor(() => expect(answers).toHaveLength(2));
    expect(list.items).toEqual(["first"]);
    answers[1](["second"]);
    await vi.waitFor(() => expect(list.items).toEqual(["second"]));
    expect(answers).toHaveLength(2);
  });

  it("stops after a page fails until it's loaded again, and says why unless the daemon can't be reached", async () => {
    const { load } = daemon(9);
    const list = paged(load);
    await list.restart();
    load.mockRejectedValueOnce(new Error("Boom"));
    await list.more();
    expect(list.error).toContain("Boom");
    await list.more();
    expect(list.items).toHaveLength(2);
    await list.reload();
    expect(list.error).toBeNull();
    load.mockRejectedValueOnce(new DaemonUnavailableError("gone"));
    await list.more();
    expect(list.error).toBeNull();
    expect(list.items).toHaveLength(2);
  });
});
