// The installed plugins the extras have a newer version of, one list for the whole app: the sidebar's app icons and
// Settings count, and the Settings tabs' Plugins count, read it. Every update in the app goes through it, so the list
// drops the plugin the moment its update succeeds and is read again from the daemon, instead of waiting for an event
// that each copy of the list would have to hear on its own.
import { getContext, setContext } from "svelte";
import type { DaemonClient } from "./api/client";
import type { McpServerStatus, PluginUpdate, Skill } from "./api/types";
import { resource, type Resource } from "./daemon.svelte";

export class AvailableUpdates {
  constructor(
    private readonly client: DaemonClient,
    private readonly list: Resource<PluginUpdate[]>,
  ) {}

  get data(): PluginUpdate[] | undefined {
    return this.list.data;
  }

  /** Install the server again from its repository; `values` for the fields its new version asks for. */
  async server(name: string, values?: Record<string, string>): Promise<McpServerStatus> {
    const status = await this.client.mcp.updateFromRepository(name, values);
    this.updated("server", name);
    return status;
  }

  /** Install the skill again from its repository. */
  async skill(name: string): Promise<Skill> {
    const skill = await this.client.skills.updateInstalled(name);
    this.updated("skill", name);
    return skill;
  }

  private updated(kind: string, name: string): void {
    this.list.data = this.list.data?.filter((u) => u.kind !== kind || u.name !== name);
    this.list.refresh();
  }
}

const KEY = Symbol("availableUpdates");

/** Call in the app shell's setup; its pages and sidebar take it with useUpdates. */
export function provideUpdates(client: DaemonClient): AvailableUpdates {
  // A new listing of the extras, an install or update, or the setting changes what's newer.
  const list = resource((c) => c.repositories.updates(), ["plugins", "mcp", "skills", "settings"]);
  const updates = new AvailableUpdates(client, list);
  setContext(KEY, updates);
  return updates;
}

export function useUpdates(): AvailableUpdates {
  const updates = getContext<AvailableUpdates | undefined>(KEY);
  if (updates === undefined) throw new Error("useUpdates outside the app layout");
  return updates;
}
