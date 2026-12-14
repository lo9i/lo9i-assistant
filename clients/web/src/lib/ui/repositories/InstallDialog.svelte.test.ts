// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EventHub } from "$lib/api/eventHub";
import { ApiError } from "$lib/api/errors";
import type { FoundServer } from "$lib/api/types";
import InstallDialog from "./InstallDialog.svelte";

const fakes = vi.hoisted(() => ({
  notices: { notify: vi.fn(), report: vi.fn() },
  install: vi.fn<() => Promise<unknown>>(),
  hub: { current: null as unknown },
}));
vi.mock("$lib/daemon.svelte", () => ({
  useDaemon: () => ({ client: { repositories: { install: fakes.install } }, hub: fakes.hub.current, notices: fakes.notices }),
}));

const projects: FoundServer = {
  name: "projects",
  description: "Your code projects",
  transport: "stdio",
  fields: [],
  trusted: true,
  skill: true,
  page: false,
  channel: false,
  known_fields: [],
  steps: [],
  installed: false,
  version: "0.1.0",
  installed_version: "",
  category: "software/factory",
  model_login: "",
  ssh_agent: false,
  login_session: false,
  oauth: "",
  subagent: "",
  check: false,
  agent: "",
  email: false,
};

const ownerAsked = {
  thread_id: "",
  interrupt_id: "i1",
  request: { tool: "plugins from https://github.com/lo9i/lo9i-assistant-extras", command: "projects: {bin}/projects-mcp" },
  device: "Mac",
  chat_only: true,
};

function pressInstall(): void {
  const install = [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.trim() === "Install");
  install!.click();
}

describe("installing a plugin the agent offers", () => {
  afterEach(() => {
    vi.clearAllMocks();
    document.body.innerHTML = "";
  });

  // A paired browser's install of a plugin that runs code waits for the owner's approval on a chat channel; the
  // dialog only said "Installing…", so it read as Install doing nothing, and a new message declined the offer,
  // taking the dialog away with the install still waiting: how it ended was never shown.
  it("says it waits for the approval on the chat channel, and how it ended once the dialog is gone", async () => {
    const hub = new EventHub();
    fakes.hub.current = hub;
    let refuse: (e: unknown) => void = () => {};
    fakes.install.mockImplementation(() => new Promise((_, reject) => (refuse = reject)));
    const onclose = vi.fn();
    const dialog = mount(InstallDialog, { target: document.body, props: { server: projects, onclose, onhide: () => {} } });
    flushSync();
    pressInstall();
    flushSync();
    hub.dispatch({ kind: "asking", data: ownerAsked });
    flushSync();
    expect(document.body.textContent).toContain("approve it on your chat channel");
    expect(document.body.textContent).toContain("Waiting for your approval");

    unmount(dialog);
    refuse(new ApiError(403, "It was rejected."));
    await vi.waitFor(() => expect(fakes.notices.notify).toHaveBeenCalledWith("Projects wasn't installed: It was rejected.", "error"));
    expect(onclose).not.toHaveBeenCalled();
  });

  it("answers the offer once it's installed while the dialog shows", async () => {
    fakes.hub.current = new EventHub();
    fakes.install.mockResolvedValue({ skills: [], servers: [] });
    const onclose = vi.fn();
    const dialog = mount(InstallDialog, { target: document.body, props: { server: projects, onclose, onhide: () => {} } });
    flushSync();
    pressInstall();
    await vi.waitFor(() => expect(onclose).toHaveBeenCalledWith(["projects"]));
    expect(fakes.notices.notify).not.toHaveBeenCalled();
    unmount(dialog);
  });
});
