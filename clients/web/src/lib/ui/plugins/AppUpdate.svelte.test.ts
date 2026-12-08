// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PluginUpdate } from "$lib/api/types";
import InList from "./AppUpdateInList.test.svelte";

const fakes = vi.hoisted(() => ({
  notices: { notify: vi.fn(), report: vi.fn() },
  server: vi.fn<(name: string) => Promise<unknown>>(),
}));
vi.mock("$lib/daemon.svelte", () => ({ useDaemon: () => ({ notices: fakes.notices }) }));
vi.mock("$lib/availableUpdates.svelte", () => ({ useUpdates: () => ({ server: fakes.server }) }));

describe("the sidebar's update badge", () => {
  afterEach(() => {
    vi.clearAllMocks();
    document.body.innerHTML = "";
  });

  // A working update drops the plugin from the list before it returns, which takes the badge away: reading its
  // plugin then said "Cannot read properties of undefined (reading 'name')" instead of that it was updated.
  it("says the plugin was updated after the update took its badge away", async () => {
    const listed = $state({
      list: [{ kind: "server", name: "wifi-radar", installed_version: "1.6.0", version: "1.6.1" }] as PluginUpdate[],
    });
    fakes.server.mockImplementation(async () => {
      listed.list = [];
    });
    const app = mount(InList, { target: document.body, props: { listed } });
    flushSync();
    document.querySelector<HTMLButtonElement>(".app-update")!.click();
    await vi.waitFor(() => expect(fakes.notices.notify).toHaveBeenCalled());
    expect(fakes.server).toHaveBeenCalledWith("wifi-radar");
    expect(fakes.notices.report).not.toHaveBeenCalled();
    expect(document.querySelector(".app-update")).toBeNull();
    unmount(app);
  });
});
