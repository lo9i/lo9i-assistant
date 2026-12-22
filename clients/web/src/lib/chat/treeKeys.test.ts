import { describe, expect, it } from "vitest";
import type { FolderEntry } from "$lib/api/types";
import type { Listing } from "./folderTree.svelte";
import { TYPED_RESET_MS, TypeAhead, arrowMove, clipboardShortcut, shownEntries } from "./treeKeys";

function entry(path: string, folder = false): FolderEntry {
  return { name: path.split("/").pop() ?? path, path, folder, size: 0, deleted: false };
}

const listings: Record<string, Listing> = {
  "": {
    contents: {
      path: "",
      root: "/repo",
      truncated: false,
      entries: [entry("docs", true), entry("src", true), entry("README.md"), entry("run.sh")],
    },
  },
  src: { contents: { path: "src", root: "/repo", truncated: false, entries: [entry("src/app.py"), entry("src/server.py")] } },
  docs: { contents: { path: "docs", root: "/repo", truncated: false, entries: [entry("docs/guide.md")] } },
};
const paths = (opened: Record<string, boolean>) => shownEntries(listings, opened).map((e) => e.path);

describe("shownEntries", () => {
  it("lists an open folder's entries right after it, a closed one's not at all", () => {
    expect(paths({ src: true })).toEqual(["docs", "src", "src/app.py", "src/server.py", "README.md", "run.sh"]);
    expect(paths({})).toEqual(["docs", "src", "README.md", "run.sh"]);
  });

  it("lists only what `shows` keeps, a folder picker's folders", () => {
    const folders = shownEntries(listings, { src: true }, (e) => e.folder).map((e) => e.path);
    expect(folders).toEqual(["docs", "src"]);
  });
});

describe("arrowMove", () => {
  const opened = { src: true };
  const entries = shownEntries(listings, opened);

  it("moves up and down within the rows shown, to the ends with Home and End", () => {
    expect(arrowMove("ArrowDown", entries, null, opened)).toEqual({ kind: "cursor", path: "docs" });
    expect(arrowMove("ArrowDown", entries, "src", opened)).toEqual({ kind: "cursor", path: "src/app.py" });
    expect(arrowMove("ArrowUp", entries, "README.md", opened)).toEqual({ kind: "cursor", path: "src/server.py" });
    expect(arrowMove("ArrowDown", entries, "run.sh", opened)).toEqual({ kind: "cursor", path: "run.sh" });
    expect(arrowMove("End", entries, "docs", opened)).toEqual({ kind: "cursor", path: "run.sh" });
    expect(arrowMove("Home", entries, "run.sh", opened)).toEqual({ kind: "cursor", path: "docs" });
  });

  it("opens a folder with Right or Enter, goes into an open one with Right, and opens a file with Enter", () => {
    expect(arrowMove("ArrowRight", entries, "docs", opened)).toEqual({ kind: "open", path: "docs" });
    expect(arrowMove("Enter", entries, "docs", opened)).toEqual({ kind: "open", path: "docs" });
    expect(arrowMove("ArrowRight", entries, "src", opened)).toEqual({ kind: "cursor", path: "src/app.py" });
    expect(arrowMove("ArrowRight", entries, "README.md", opened)).toBeNull();
    expect(arrowMove("Enter", entries, "src/app.py", opened)).toEqual({ kind: "file", path: "src/app.py" });
  });

  it("closes an open folder with Left, and otherwise goes to the parent", () => {
    expect(arrowMove("ArrowLeft", entries, "src", opened)).toEqual({ kind: "close", path: "src" });
    expect(arrowMove("ArrowLeft", entries, "src/server.py", opened)).toEqual({ kind: "cursor", path: "src" });
    expect(arrowMove("ArrowLeft", entries, "README.md", opened)).toBeNull();
  });
});

describe("TypeAhead", () => {
  const entries = shownEntries(listings, { src: true });

  function typing() {
    let time = 0;
    const ahead = new TypeAhead(() => time);
    return { ahead, wait: (ms: number) => (time += ms) };
  }

  it("jumps to the first name starting with what was typed, building it up", () => {
    const { ahead, wait } = typing();
    expect(ahead.next("S", entries, null)).toBe("src");
    wait(200);
    expect(ahead.next("e", entries, "src")).toBe("src/server.py");
    wait(200);
    expect(ahead.next("x", entries, "src/server.py")).toBeNull();
  });

  it("starts again after a second without typing", () => {
    const { ahead, wait } = typing();
    ahead.next("s", entries, null);
    wait(TYPED_RESET_MS + 1);
    expect(ahead.next("r", entries, "src")).toBe("README.md");
  });

  it("goes through the names starting with a letter typed again, from the top after the last", () => {
    const { ahead, wait } = typing();
    expect(ahead.next("r", entries, null)).toBe("README.md");
    wait(100);
    expect(ahead.next("r", entries, "README.md")).toBe("run.sh");
    wait(100);
    expect(ahead.next("r", entries, "run.sh")).toBe("README.md");
  });
});

describe("clipboardShortcut", () => {
  const key = (init: KeyboardEventInit) =>
    ({ code: "KeyC", key: "c", ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...init }) as KeyboardEvent;

  it("copies the entry with Cmd+C, its path with Cmd+Shift+C, and pastes with Cmd+V", () => {
    expect(clipboardShortcut(key({ metaKey: true }))).toBe("copy");
    expect(clipboardShortcut(key({ metaKey: true, shiftKey: true, key: "C" }))).toBe("copyPath");
    expect(clipboardShortcut(key({ metaKey: true, code: "KeyV", key: "v" }))).toBe("paste");
  });

  it("leaves Ctrl, Alt, the bare keys and other keys alone", () => {
    expect(clipboardShortcut(key({ ctrlKey: true }))).toBeNull();
    expect(clipboardShortcut(key({ ctrlKey: true, code: "KeyV" }))).toBeNull();
    expect(clipboardShortcut(key({ metaKey: true, altKey: true }))).toBeNull();
    expect(clipboardShortcut(key({}))).toBeNull();
    expect(clipboardShortcut(key({ metaKey: true, code: "KeyX", key: "x" }))).toBeNull();
  });
});
