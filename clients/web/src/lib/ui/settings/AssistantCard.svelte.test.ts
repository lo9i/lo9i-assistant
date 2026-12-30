// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import ConnectionBanner from "../ConnectionBanner.svelte";
import AssistantCard from "./AssistantCard.svelte";

const daemon = vi.hoisted(() => ({ listeners: [] as { kinds: string[]; heard: (data: Record<string, unknown>) => void }[] }));
const pending = { ending: "restart", waiting_for_runs: 1, can_take_back: true };

vi.mock("$app/state", () => ({ updated: { check: async () => false } }));
vi.mock("$lib/settingsCards.svelte", () => ({ useSettingsCards: () => ({ collapsed: () => false, waiting: false }) }));
vi.mock("$lib/daemon.svelte", async () => {
  const { fakeSystem } = await import("./system.fixtures");
  const announced = async () => {
    for (const { kinds, heard } of daemon.listeners) if (kinds.includes("ending")) heard(pending);
    return { waiting_for_runs: 1 };
  };
  return {
    external: () => ({ current: "open" }),
    useDaemon: () => ({
      client: {
        system: { restart: announced, ending: async () => ({ ending: "" }), startup: async () => null },
        logs: { options: async () => null },
      },
      hub: {
        on: (kinds: string[], heard: (data: Record<string, unknown>) => void) => {
          daemon.listeners.push({ kinds, heard });
          return () => {};
        },
        onReconnect: () => () => {},
      },
      notices: { report: vi.fn() },
    }),
    resource: (load: (client: unknown) => unknown) => ({ data: load(fakeSystem()), reload: () => {} }),
  };
});

const mounted: Record<string, unknown>[] = [];
afterEach(() => {
  for (const component of mounted.splice(0)) void unmount(component);
  document.body.replaceChildren();
});

const button = (text: string) => [...document.querySelectorAll("button")].filter((b) => b.textContent?.trim() === text).at(-1)!;
const banner = () => document.querySelector(".banner");

async function restart(): Promise<void> {
  button("Restart").click();
  flushSync();
  button("Restart").click(); // The confirmation's, the last on the page.
  await vi.waitFor(() => {
    flushSync();
    expect(banner()?.textContent).toContain("Restart pending:");
  });
}

describe("restarting from the Assistant card", () => {
  it("shows the notice with Cancel and Now and no dialog, again when it was put away", async () => {
    mounted.push(mount(ConnectionBanner, { target: document.body, props: { name: "lo9i" } }));
    mounted.push(mount(AssistantCard, { target: document.body }));
    flushSync();

    await restart();
    expect(document.querySelector("[role=dialog]")).toBeNull();
    expect(button("Cancel")).toBeDefined();
    expect(button("Now")).toBeDefined();

    document.querySelector<HTMLButtonElement>(".banner .dismiss")!.click();
    flushSync();
    expect(banner()).toBeNull();
    await restart();
  });
});
