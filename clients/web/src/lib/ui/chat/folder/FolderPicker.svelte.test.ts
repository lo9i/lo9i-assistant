// @vitest-environment jsdom
import { flushSync, mount, tick, unmount } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { FolderContents, FolderEntry } from "$lib/api/types";
import FolderPicker from "./FolderPicker.svelte";

function entry(path: string, folder = true): FolderEntry {
  return { name: path.split("/").pop() ?? path, path, folder, size: 0, deleted: false };
}

const home: Record<string, FolderEntry[]> = {
  "": [entry(".config"), entry("Desktop"), entry("notes.txt", false), entry("projects"), entry("photos")],
  projects: [entry("projects/app"), entry("projects/lo9i")],
};

vi.mock("$lib/daemon.svelte", () => ({
  useDaemon: () => ({
    client: {
      conversations: { agentFolders: async () => ({ home: "/Users/me", workspace: "/Users/me/.lo9i/claude-workspace", recent: [] }) },
      folders: {
        home: () => ({
          contents: async (path: string): Promise<FolderContents> => ({
            path,
            root: "/Users/me",
            truncated: false,
            entries: home[path] ?? [],
          }),
        }),
      },
    },
    notices: { report: vi.fn() },
  }),
}));

/** The picker opened on `start`, once it listed the folders down to it. */
async function opened(start: string | null) {
  const onpick = vi.fn();
  const app = mount(FolderPicker, { target: document.body, props: { title: "Pick", start, onpick } });
  for (let i = 0; i < 10; i++) await tick();
  flushSync();
  return { onpick, close: () => unmount(app) };
}

function type(key: string): void {
  document.activeElement?.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  flushSync();
}

async function settled(): Promise<void> {
  for (let i = 0; i < 5; i++) await tick();
  flushSync();
}

const use = () => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.trim() === "Use this folder")!;

// jsdom lays nothing out, so it has nothing to scroll a row into view with.
Element.prototype.scrollIntoView = () => {};

describe("the folder picker from the keyboard", () => {
  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("takes typing as soon as it opens, picking the folder it jumps to", async () => {
    const { onpick, close } = await opened(null);
    expect(document.activeElement?.getAttribute("data-path")).toBe("Desktop");
    type("p");
    await settled();
    expect(document.activeElement?.getAttribute("data-path")).toBe("projects");
    type("h");
    await settled();
    expect(document.activeElement?.getAttribute("data-path")).toBe("photos");
    use().click();
    expect(onpick).toHaveBeenCalledWith("/Users/me/photos");
    close();
  });

  it("starts on the folder it opens on and moves through the folders shown only", async () => {
    const { onpick, close } = await opened("~/projects");
    expect(document.activeElement?.getAttribute("data-path")).toBe("projects");
    type("ArrowUp");
    await settled();
    expect(document.activeElement?.getAttribute("data-path")).toBe("Desktop");
    type("Enter");
    type("ArrowDown");
    await settled();
    expect(document.activeElement?.getAttribute("data-path")).toBe("projects");
    type("ArrowDown");
    await settled();
    expect(document.activeElement?.getAttribute("data-path")).toBe("projects/app");
    use().click();
    expect(onpick).toHaveBeenCalledWith("/Users/me/projects/app");
    close();
  });
});
