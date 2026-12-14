import { render } from "svelte/server";
import { describe, expect, it, vi } from "vitest";
import FolderPicker from "./FolderPicker.svelte";

vi.mock("$lib/daemon.svelte", () => ({ useDaemon: () => ({ client: { folders: {}, conversations: {} }, notices: {} }) }));

// Where it opens and what it answers are lib/folderPick.test.ts; the tree it shows is folder.test.ts's FolderLevel.
describe("FolderPicker", () => {
  it("asks with its title, with a way out, until the daemon lists the folders", () => {
    const { body } = render(FolderPicker, {
      props: { title: "Where should Claude Code work?", start: null, quick: true, onpick: () => {} },
    });
    expect(body).toContain("Where should Claude Code work?");
    expect(body).toContain("Cancel");
    expect(body).toMatch(/<button[^>]*disabled[^>]*>Use this folder</);
  });
});
