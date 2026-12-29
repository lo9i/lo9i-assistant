// @vitest-environment jsdom
import { flushSync, mount, unmount, type Snippet } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UploadedFile } from "$lib/api/types";
import { attachmentTab } from "$lib/chat/detailTabs.svelte";
import { attachedFile } from "$lib/files";
import Attachments from "./Attachments.svelte";
import DetailTabs from "../DetailTabs.svelte";
import AttachmentView from "./AttachmentView.svelte";
// A text file loads it; here it's there already.
import "$lib/editor/codeEditor";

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
  return {
    path: `id/${name}`,
    full_path: `/up/id/${name}`,
    name,
    media_type,
    size: 2048,
    uploaded_at,
    thread_id: "t",
    conversation: "",
    tool: "",
    ...fields,
  };
}

let shown: Record<string, unknown> | null = null;
let strip: Record<string, unknown> | null = null;

async function show(listed: UploadedFile[], current: string | null = null, onopen = vi.fn()): Promise<HTMLElement> {
  files.ofConversation.mockResolvedValue(listed);
  const target = document.createElement("div");
  document.body.append(target);
  shown = mount(Attachments, { target, props: { threadId: "t", current, onopen } });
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
  if (strip) await unmount(strip);
  strip = null;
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

  it("opens one in a tab, never in the panel, and marks the one shown", async () => {
    const onopen = vi.fn();
    const list = await show([file("a.pdf", "application/pdf"), file("b.pdf", "application/pdf")], "attachment:id/b.pdf", onopen);
    expect(list.querySelector('[aria-current="true"]')?.textContent).toBe("b.pdf");
    list.querySelector<HTMLElement>("li button")?.click();
    expect(onopen).toHaveBeenCalledWith(expect.objectContaining({ kind: "attachment", key: "attachment:id/a.pdf" }));
    flushSync();
    expect(files.content).not.toHaveBeenCalled();
  });

  it("says when there are none", async () => {
    expect((await show([])).textContent).toContain("No attachments yet");
  });
});

describe("an attachment in its tab", () => {
  async function view(name: string, type: string, content: BlobPart, found: string): Promise<HTMLElement> {
    Range.prototype.getClientRects = () => [] as unknown as DOMRectList;
    files.content.mockResolvedValueOnce(new Blob([content]));
    const target = document.createElement("div");
    document.body.append(target);
    const attached = file(name, type);
    shown = mount(AttachmentView, { target, props: { file: attached } });
    const { actions } = shown as { actions: () => Snippet };
    const tab = attachmentTab(attached);
    strip = mount(DetailTabs, { target, props: { cards: [tab], shown: tab.key, actions: actions(), onshow: vi.fn(), onclose: vi.fn() } });
    expect(target.querySelector('[role="tab"][title]')?.getAttribute("title")).toBe(`/up/id/${name}`);
    expect(target.querySelector(".strip .actions")?.textContent).toContain("2.0 KB");
    await vi.waitFor(() => expect(target.querySelector(found)).not.toBeNull());
    expect(target.querySelector("a[download]")?.getAttribute("download")).toBe(name);
    expect(target.querySelector('[target="_blank"]')).toBeNull();
    return target;
  }

  it.each([
    ["shot.png", "image/png", "img"],
    ["logo.svg", "image/svg+xml", "img"],
    ["a.pdf", "application/pdf", "iframe"],
    ["a.mp3", "audio/mpeg", "audio"],
    ["a.mp4", "video/mp4", "video"],
  ])("shows %s in place", async (name, type, element) => {
    expect((await view(name, type, "x", element)).querySelector(element)?.getAttribute("src")).toBe("blob:shown");
  });

  it("shows text in the app's editor, a page's source too, only to read", async () => {
    const tab = await view("page.html", "text/html", "<b>hi</b>", ".cm-content");
    expect(tab.querySelector(".cm-line")?.textContent).toBe("<b>hi</b>");
    expect(tab.querySelector("iframe, b")).toBeNull();
    expect(tab.querySelector(".cm-content")?.getAttribute("aria-readonly")).toBe("true");
  });

  it("says when it can't be shown", async () => {
    const tab = await view("a.zip", "application/zip", new Uint8Array([80, 75, 0, 255]), "p.text-meta");
    expect(tab.textContent).toContain("Can't be previewed");
  });

  it("isn't fetched while another tab shows", () => {
    shown = mount(AttachmentView, { target: document.body, props: { file: file("a.pdf", "application/pdf"), hidden: true } });
    flushSync();
    expect(files.content).not.toHaveBeenCalled();
  });
});

describe("attachedFile", () => {
  const listed = [file("shot.png", "image/png", { path: "2/shot.png" }), file("a.pdf", "application/pdf", { path: "3/a.pdf" })];
  const notes = ["1/shot.png", "2/shot.png", "3/a.pdf"].map((p) => `[File ${p.slice(2)} (x/y), saved at /up/${p}]`);

  it("tells files of the same name apart, one gone from disk included", () => {
    const names = ["shot.png", "shot.png", "a.pdf"];
    expect(names.map((_, i) => attachedFile(names, i, notes, listed)?.path)).toEqual([undefined, "2/shot.png", "3/a.pdf"]);
  });
});
