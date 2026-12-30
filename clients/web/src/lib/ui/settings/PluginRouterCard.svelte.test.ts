// @vitest-environment jsdom
import { flushSync, mount, tick, unmount } from "svelte";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import PluginRouterCard from "./PluginRouterCard.svelte";

const daemon = vi.hoisted(() => ({
  setting: { enabled: false, provider: "ollama", model: "", threshold: 0.3 },
  providers: [
    { id: "anthropic", name: "Anthropic", decides: false },
    { id: "ollama", name: "Ollama", decides: true },
  ],
  decisionModels: vi.fn(),
  setPluginRouter: vi.fn(),
}));
vi.mock("$lib/daemon.svelte", () => {
  const model = { ...daemon, pluginRouter: () => "setting", providers: () => "providers" };
  return {
    useDaemon: () => ({ client: { model }, hub: { on: () => () => {} }, notices: {} }),
    resource: (load: (c: unknown) => "setting" | "providers") => ({ data: daemon[load({ model })], reload: () => {} }),
  };
});

let card: ReturnType<typeof mount>;
beforeEach(() => {
  daemon.decisionModels.mockResolvedValue([
    { id: "d1", name: "d1" },
    { id: "a-decider", name: "a-decider" },
  ]);
  daemon.setPluginRouter.mockResolvedValue({ setting: daemon.setting, problem: "" });
});
afterEach(() => {
  void unmount(card);
  document.body.innerHTML = "";
  vi.clearAllMocks();
});

async function open(): Promise<void> {
  card = mount(PluginRouterCard, { target: document.body });
  await settled();
}

async function settled(): Promise<void> {
  for (let i = 0; i < 5; i++) await tick();
  flushSync();
}

function picker(label: string): HTMLSelectElement {
  return document.querySelector<HTMLSelectElement>(`select[aria-label="${label}"]`)!;
}

async function save(): Promise<void> {
  document.querySelector<HTMLFormElement>("form")!.dispatchEvent(new SubmitEvent("submit", { cancelable: true }));
  await settled();
}

it("picks a provider with decision models and one of them, the suggested one until another is", async () => {
  await open();
  expect([...picker("Provider").options].map((o) => o.text)).toEqual(["Ollama"]);
  expect([...picker("Decision model").options].map((o) => o.text)).toEqual(["a-decider", "d1"]);
  expect(picker("Decision model").value).toBe("d1");
  expect(document.querySelector("input:not([type=range])")).toBeNull();
  document.querySelector<HTMLButtonElement>("[role=switch]")!.click();
  expect(daemon.setPluginRouter).not.toHaveBeenCalled();
  await save();
  expect(daemon.setPluginRouter).toHaveBeenCalledWith({ enabled: true, provider: "ollama", model: "d1", threshold: 0.3 });
});

it("says it's saved and why its model didn't answer, not as an error", async () => {
  daemon.setPluginRouter.mockResolvedValue({ setting: daemon.setting, problem: "Couldn't reach Ollama at http://x." });
  await open();
  await save();
  expect(document.body.textContent).toContain("Couldn't reach Ollama at http://x.");
  expect(document.querySelector(".error-text")).toBeNull();
});

it("says when there's no decision model to pick", async () => {
  daemon.decisionModels.mockResolvedValue([]);
  await open();
  expect(picker("Decision model").disabled).toBe(true);
  expect(document.body.textContent).toContain("no decision models");
});
