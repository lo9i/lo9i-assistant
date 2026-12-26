// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UploadedFile } from "$lib/api/types";
import Attachments from "./Attachments.svelte";

const files = vi.hoisted(() => ({
  ofConversation: vi.fn<(threadId: string) => Promise<unknown[]>>(),
  content: vi.fn(async () => new Blob(["x"])),
}));

vi.mock("$lib/daemon.svelte", async (actual) => {
  const real = await actual<typeof import("$lib/daemon.svelte")>();
  const client = { files };
  return {
    ...real,
    useDaemon: () => ({ client }),
    resource: (load: (c: unknown) => Promise<unknown>) => {
      const loaded = new real.Resource(() => load(client));
      loaded.reload();
      return loaded;
    },
  };
});

function file(name: string, media_type: string, fields: Partial<UploadedFile> = {}): UploadedFile {
  const uploaded_at = "2026-12-26T12:00:00+00:00";
  return { path: `id/${name}`, name, media_type, size: 2048, uploaded_at, thread_id: "t", conversation: "", tool: "", ...fields };
}

let shown: Record<string, unknown> | null = null;

async function show(listed: UploadedFile[]): Promise<HTMLElement> {
  files.ofConversation.mockResolvedValue(listed);
  const target = document.createElement("div");
  document.body.append(target);
  shown = mount(Attachments, { target, props: { threadId: "t" } });
  await vi.waitFor(() => expect(target.querySelector("li, .empty")).not.toBeNull());
  return target;
}

beforeEach(() => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(private readonly seen: (entries: { isIntersecting: boolean }[]) => void) {}
      observe = () => this.seen([{ isIntersecting: true }]);
      disconnect = () => {};
    },
  );
  URL.createObjectURL = vi.fn(() => "blob:shown");
  URL.revokeObjectURL = vi.fn();
});

afterEach(async () => {
  if (shown) await unmount(shown);
  shown = null;
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
  files.content.mockClear();
});

describe("Attachments", () => {
  it("lists the conversation's files with their size, and the tool that brought one", async () => {
    const list = await show([file("a.pdf", "application/pdf"), file("b.txt", "text/plain", { tool: "mcp__charts__draw" })]);
    expect(files.ofConversation).toHaveBeenCalledWith("t");
    expect([...list.querySelectorAll(".card .task")].map((e) => e.textContent)).toEqual(["a.pdf", "b.txt"]);
    expect(list.textContent).toContain("2.0 KB");
    expect(list.textContent).toContain("charts: draw");
    // Only images are fetched before they're opened.
    expect(files.content).not.toHaveBeenCalled();
  });

  it("shows an image small", async () => {
    const list = await show([file("shot.png", "image/png")]);
    await vi.waitFor(() => expect(list.querySelector("img")?.getAttribute("src")).toBe("blob:shown"));
    expect(files.content).toHaveBeenCalledWith({ path: "id/shot.png" });
  });

  it("opens one under its card, to open or download, and closes it", async () => {
    const list = await show([file("a.pdf", "application/pdf")]);
    const row = list.querySelector<HTMLElement>("li button");
    row?.click();
    await vi.waitFor(() => expect(list.querySelector('a[download="a.pdf"]')).not.toBeNull());
    expect(list.querySelector('a[target="_blank"]')?.getAttribute("href")).toBe("blob:shown");
    row?.click();
    flushSync();
    expect(list.querySelector("a")).toBeNull();
  });

  it("says when there are none", async () => {
    expect((await show([])).textContent).toContain("No attachments yet");
  });
});
