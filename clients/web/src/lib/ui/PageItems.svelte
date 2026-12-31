<script lang="ts">
  import type { Snippet } from "svelte";
  import type { McpServerStatus, PageItem } from "$lib/api/types";
  import { resource, useDaemon } from "$lib/daemon.svelte";

  // What a plugin's page holds, for the sidebar to list under it: loaded for each plugin on its own, so a change in one
  // doesn't start the others' servers. None for a plugin that lists none. Not loaded on `mcp` events: listing starts
  // the plugin, which is one.
  let { plugin, children }: { plugin: McpServerStatus; children: Snippet<[PageItem[]]> } = $props();
  const { hub } = useDaemon();
  const name = $derived(plugin.name);
  const lists = $derived(plugin.page_items);
  const items = resource((c) => (lists ? c.mcp.pageItems(name) : Promise.resolve([])), []);
  $effect(() => hub.on(["page_items"], (event) => event.plugin === name && items.refresh()));
</script>

{@render children(items.data ?? [])}
