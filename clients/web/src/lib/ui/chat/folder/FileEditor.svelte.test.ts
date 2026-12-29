// @vitest-environment jsdom
import { flushSync, mount, tick, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "$lib/api/errors";
import type { FilePreview, SavedFile } from "$lib/api/types";
import { unsavedEdits } from "$lib/editor/unsavedEdits";
// The panel loads it with the first file; here it's there already.
import "$lib/editor/codeEditor";
import HandedFolder from "./HandedFolder.svelte";

const fakes = vi.hoisted(() => ({
  shown: { contents: vi.fn(), file: vi.fn(), save: vi.fn() },
  notices: { report: vi.fn(), notify: vi.fn() },
  leaving: [] as ((navigation: object) => void)[],
  goto: vi.fn(),
}));
vi.mock("$app/navigation", () => ({ beforeNavigate: (asks: (n: object) => void) => fakes.leaving.push(asks), goto: fakes.goto }));
vi.mock("$lib/daemon.svelte", () => ({
  useDaemon: () => ({
    client: { folders: { home: () => fakes.shown } },
    hub: { on: () => () => {}, onReconnect: () => () => {} },
    notices: fakes.notices,
  }),
  resource: () => ({ data: false, error: null }),
}));

const file = (text: string, version: string, path = "a.py"): FilePreview => ({ path, text, version, size: text.length, truncated: false });
let panel: Record<string, unknown> | null = null;

async function settle(): Promise<void> {
  for (let i = 0; i < 5; i++) {
    await new Promise((done) => setTimeout(done));
    await tick();
  }
  flushSync();
}
async function show(): Promise<void> {
  panel = mount(HandedFolder, { target: document.body, props: { threadId: "t", handoff: null } });
  await settle();
}
async function hide(): Promise<void> {
  if (panel) await unmount(panel);
  panel = null;
}
const button = (label: string) =>
  [...document.querySelectorAll("button")].find((b) => (b.ariaLabel || b.title || b.textContent?.trim()) === label);
async function press(label: string): Promise<void> {
  const found = button(label);
  if (!found) throw new Error(`No ${label} in: ${document.body.textContent}`);
  found.click();
  await settle();
}
const lines = () => [...document.querySelectorAll(".cm-line")].map((l) => l.textContent).join("\n");
/** Typed in the editor, as CodeMirror reads what the browser changed. */
async function type(text: string): Promise<void> {
  document.querySelector(".cm-line")!.append(text);
  await settle();
}
const saveKey = () => {
  const event = { key: "s", code: "KeyS", keyCode: 83, bubbles: true, cancelable: true };
  document.querySelector(".cm-content")!.dispatchEvent(new KeyboardEvent("keydown", { ...event, ctrlKey: true }));
};

beforeEach(async () => {
  vi.clearAllMocks();
  fakes.leaving.length = 0;
  Element.prototype.scrollIntoView = () => {};
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList;
  const entry = (path: string) => ({ name: path, path, folder: false, size: 1, deleted: false });
  fakes.shown.contents.mockResolvedValue({ path: "", root: "/me", truncated: false, entries: [entry("a.py"), entry("b.py")] });
  fakes.shown.file.mockImplementation(async (path: string) => file("x = 1", "v1", path));
  fakes.shown.save.mockImplementation(async (path: string, text: string): Promise<SavedFile> => ({
    path,
    size: text.length,
    version: "v2",
  }));
  await show();
});
afterEach(async () => {
  await hide();
  for (const path of ["a.py", "b.py"]) unsavedEdits.drop("~", path);
  document.body.replaceChildren();
});

describe("a file of the folder panel in its editor", () => {
  it("is saved with the version it was read as, Save off until it's edited and after", async () => {
    await press("a.py");
    expect(lines()).toBe("x = 1");
    expect(button("Save")!.disabled).toBe(true);
    await type("0");
    fakes.shown.file.mockResolvedValue(file("x = 10", "v2"));
    await press("Save");
    expect(fakes.shown.save).toHaveBeenCalledWith("a.py", "x = 10", "v1");
    expect(button("Save")!.disabled).toBe(true);
    await type("0");
    saveKey();
    await settle();
    expect(fakes.shown.save).toHaveBeenLastCalledWith("a.py", "x = 100", "v2");
  });

  it("keeps the focus in the editor when Save is pressed", async () => {
    await press("a.py");
    await type("0");
    const down = new MouseEvent("mousedown", { bubbles: true, cancelable: true });
    button("Save")!.dispatchEvent(down);
    expect(down.defaultPrevented).toBe(true);
  });

  it("gives a file its own line endings back", async () => {
    fakes.shown.file.mockResolvedValue(file("a\r\nb\r\n", "v1"));
    await press("a.py");
    await type("!");
    await press("Save");
    expect(fakes.shown.save).toHaveBeenCalledWith("a.py", "a!\r\nb\r\n", "v1");
  });

  it("keeps the edits when the file changed on disk, until the user reloads it", async () => {
    await press("a.py");
    await type("0");
    fakes.shown.save.mockRejectedValue(new ApiError(409, "changed"));
    await press("Save");
    expect(document.body.textContent).toContain("changed on disk");
    expect(lines()).toBe("x = 10");
    fakes.shown.file.mockResolvedValue(file("x = 2", "v9"));
    await press("Refresh");
    expect(lines()).toBe("x = 10");
    await press("Discard mine and reload");
    expect(lines()).toBe("x = 2");
    expect(document.body.textContent).not.toContain("changed on disk");
  });

  it("shows what's on disk now, read again without edits, and keeps edits of a file gone", async () => {
    await press("a.py");
    fakes.shown.file.mockResolvedValue(file("x = 2", "v2"));
    await press("Refresh");
    expect(lines()).toBe("x = 2");
    await type("0");
    fakes.shown.file.mockRejectedValue(new ApiError(404, "a.py isn't there."));
    await press("Refresh");
    expect(lines()).toBe("x = 20");
    expect(document.body.textContent).toContain("a.py isn't there.");
  });

  it("asks before going back or to another page with edits not saved", async () => {
    await press("a.py");
    await type("0");
    await press("Back to the files");
    expect(document.body.textContent).toContain("Leave without saving?");
    await press("Cancel");
    expect(lines()).toBe("x = 10");

    const to = { url: new URL("http://localhost/app/home") };
    const cancel = vi.fn();
    fakes.leaving[0]({ to, cancel, willUnload: false });
    await settle();
    expect(cancel).toHaveBeenCalled();
    await press("Discard changes");
    expect(fakes.goto).toHaveBeenCalledWith(to.url);

    await press("Back to the files");
    expect(document.querySelector(".cm-editor")).toBeNull();
    expect(unsavedEdits.of("~")).toBeNull();
  });

  it("loses the edits the user discards", async () => {
    await press("a.py");
    await type("0");
    await press("Back to the files");
    await press("Discard changes");
    expect(document.querySelector(".cm-editor")).toBeNull();
    expect(unsavedEdits.of("~")).toBeNull();
    await press("a.py");
    expect(lines()).toBe("x = 1");
  });

  it("opens in a tab of its own where the panel is given one, never in the panel", async () => {
    await hide();
    const [onopen, onrefresh] = [vi.fn(), vi.fn()];
    const props = { threadId: "t", handoff: null, onopen, onrefresh, current: "file:/me/b.py" };
    panel = mount(HandedFolder, { target: document.body, props });
    await settle();
    expect(document.querySelector(".row.picked")?.textContent).toContain("b.py");
    await press("a.py");
    expect(onopen).toHaveBeenCalledWith(expect.objectContaining({ key: "file:/me/a.py", folder: "~", path: "a.py" }));
    expect(fakes.shown.file).not.toHaveBeenCalled();
    expect(button("b.py")).toBeDefined();
    await press("Refresh");
    expect(onrefresh).toHaveBeenCalledOnce();
  });

  it("has edits back where the panel went away without asking", async () => {
    await press("a.py");
    await type("0");
    await hide();
    expect(fakes.notices.notify).toHaveBeenCalledWith(expect.stringContaining("a.py"), "info");
    await show();
    expect(lines()).toBe("x = 10");
    expect(button("Save")!.disabled).toBe(false);
    await press("Save");
    expect(fakes.shown.save).toHaveBeenCalledWith("a.py", "x = 10", "v1");
  });
});
