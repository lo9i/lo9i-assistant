// @vitest-environment jsdom
import { flushSync, mount, tick, unmount, type Snippet } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "$lib/api/errors";
import { detailTabs, fileTab } from "$lib/chat/detailTabs.svelte";
import { unsavedEdits } from "$lib/editor/unsavedEdits";
// A tab loads it with the first file; here it's there already.
import "$lib/editor/codeEditor";
import DetailTabs from "./DetailTabs.svelte";
import FileTabs from "./FileTabs.svelte";

const fakes = vi.hoisted(() => ({
  shown: { hasChanges: true, file: vi.fn(), diff: vi.fn(), save: vi.fn(), delete: vi.fn() },
  notices: { report: vi.fn(), notify: vi.fn() },
  events: [] as ((data: object) => void)[],
}));
vi.mock("$app/navigation", () => ({ beforeNavigate: () => {}, goto: vi.fn() }));
vi.mock("$lib/daemon.svelte", () => ({
  useDaemon: () => ({
    client: { folders: { at: () => fakes.shown } },
    hub: { on: (_: string[], heard: (data: object) => void) => (fakes.events.push(heard), () => {}), onReconnect: () => () => {} },
    notices: fakes.notices,
  }),
  resource: () => ({ data: true, error: null }),
}));

const [a, b] = ["a.py", "b.py"].map((path) => fileTab("/repo", "/repo", path));
const onchanged = vi.fn();
let strip: Record<string, unknown>;
let tabs: { close: (key: string) => void; actions: () => Snippet | undefined } & Record<string, unknown>;

async function settle(): Promise<void> {
  for (let i = 0; i < 5; i++) {
    await new Promise((done) => setTimeout(done));
    await tick();
  }
  flushSync();
}
async function show(): Promise<void> {
  const props = {
    threadId: "t",
    get files() {
      return detailTabs.of("t").open as (typeof a)[];
    },
    get shown() {
      return detailTabs.of("t").shown;
    },
    onchanged,
  };
  tabs = mount(FileTabs, { target: document.body, props }) as typeof tabs;
  const inStrip = {
    get cards() {
      return detailTabs.of("t").open;
    },
    get shown() {
      return detailTabs.of("t").shown;
    },
    get actions() {
      return tabs.actions();
    },
    onshow: vi.fn(),
    onclose: vi.fn(),
  };
  strip = mount(DetailTabs, { target: document.body, props: inStrip });
  await settle();
}
const panel = (name: string) => document.querySelector<HTMLElement>(`[role="tabpanel"][aria-label="${name}"]`);
const lines = (name: string) => [...(panel(name)?.querySelectorAll(".cm-line") ?? [])].map((l) => l.textContent).join("\n");
async function press(label: string): Promise<void> {
  const found = [...document.querySelectorAll("button")].findLast((x) => (x.ariaLabel || x.title || x.textContent?.trim()) === label);
  if (!found) throw new Error(`No ${label} in: ${document.body.textContent}`);
  found.click();
  await settle();
}
async function type(name: string, text: string): Promise<void> {
  panel(name)!.querySelector(".cm-line")!.append(text);
  await settle();
}

beforeEach(async () => {
  vi.clearAllMocks();
  fakes.events.length = 0;
  Element.prototype.scrollIntoView = () => {};
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList;
  fakes.shown.diff.mockRejectedValue(new ApiError(404, "no changes"));
  fakes.shown.file.mockImplementation(async (path: string) => ({ path, text: "x = 1", version: "v1", size: 5, truncated: false }));
  detailTabs.open("t", a);
  await show();
});
afterEach(async () => {
  await unmount(strip);
  await unmount(tabs);
  for (const file of [a, b]) {
    detailTabs.close("t", file.key);
    unsavedEdits.drop("/repo", file.path);
  }
  document.body.replaceChildren();
});

describe("the files open beside the chat", () => {
  it("keep their edits while another tab shows, reading only the one shown", async () => {
    await type("a.py", "0");
    detailTabs.open("t", b);
    await settle();
    expect(panel("a.py")!.classList.contains("behind")).toBe(true);
    expect(panel("b.py")!.classList.contains("behind")).toBe(false);
    fakes.shown.file.mockClear();
    vi.useFakeTimers();
    fakes.events[0]({ thread_id: "t" });
    fakes.events[0]({ thread_id: "t" });
    vi.advanceTimersByTime(1000);
    vi.useRealTimers();
    await settle();
    expect(fakes.shown.file.mock.calls).toEqual([["b.py"]]);
    detailTabs.show("t", a.key);
    await settle();
    expect(lines("a.py")).toBe("x = 10");
    expect(fakes.notices.notify).not.toHaveBeenCalled();
  });

  it("ask before one with edits not saved closes, showing it", async () => {
    await type("a.py", "0");
    detailTabs.show("t", null);
    await settle();
    tabs.close(a.key);
    await settle();
    expect(detailTabs.of("t").shown).toBe(a.key);
    await press("Cancel");
    expect(lines("a.py")).toBe("x = 10");
    tabs.close(a.key);
    await settle();
    await press("Discard changes");
    expect(detailTabs.of("t").open).toEqual([]);
    expect(unsavedEdits.of("/repo")).toBeNull();
  });

  it("have their edits back when the conversation shows again", async () => {
    await type("a.py", "0");
    await unmount(strip);
    await unmount(tabs);
    expect(unsavedEdits.of("/repo", "a.py")?.text).toBe("x = 10");
    await show();
    expect(lines("a.py")).toBe("x = 10");
  });

  it("open on what changed, their text a click away, and on their text once nothing did", async () => {
    tabs.close(a.key);
    fakes.shown.diff.mockResolvedValue({ path: "b.py", status: "modified", text: "@@ -1 +1 @@\n-x\n+y\n", truncated: false });
    detailTabs.open("t", b);
    await settle();
    expect(panel("b.py")!.querySelector(".line--added")?.textContent).toBe("+y");
    await press("Whole file");
    expect(lines("b.py")).toBe("x = 1");
    await press("Changes");
    fakes.shown.diff.mockRejectedValue(new ApiError(404, "no changes"));
    detailTabs.show("t", null);
    await settle();
    detailTabs.show("t", b.key);
    await settle();
    expect(lines("b.py")).toBe("x = 1");
  });

  it("have their size and buttons in the strip, for the one shown, none for the chat, and their path on hover", async () => {
    const actions = () => document.querySelector<HTMLElement>(".strip .actions");
    expect(document.querySelector('[role="tab"][title="/repo/a.py"]')).not.toBeNull();
    expect(panel("a.py")!.querySelector("header")).toBeNull();
    expect(actions()!.textContent).toContain("5 B");
    await type("a.py", "0");
    detailTabs.open("t", b);
    await settle();
    expect(actions()!.ariaLabel ?? actions()!.getAttribute("aria-label")).toBe("b.py");
    const save = () => [...actions()!.querySelectorAll("button")].find((x) => x.textContent === "Save")!;
    expect(save().disabled).toBe(true);
    detailTabs.show("t", a.key);
    await settle();
    fakes.shown.save.mockResolvedValue({ path: "a.py", size: 6, version: "v2" });
    save().click();
    await settle();
    expect(fakes.shown.save).toHaveBeenCalledWith("a.py", "x = 10", "v1");
    detailTabs.show("t", null);
    await settle();
    expect(actions()).toBeNull();
  });

  it("close once deleted, and say so to the folder panel", async () => {
    await press("Move this file to the trash");
    await press("Move to trash");
    expect(fakes.shown.delete).toHaveBeenCalledWith("a.py");
    expect(detailTabs.of("t").open).toEqual([]);
    expect(onchanged).toHaveBeenCalled();
  });
});
