<!-- The sidebar's badge as it shows it (AppUpdate.svelte.test.ts): only while its plugin is in the list of updates. -->
<script lang="ts">
  import type { PluginUpdate } from "$lib/api/types";
  import AppUpdate from "./AppUpdate.svelte";

  let { listed }: { listed: { list: PluginUpdate[] } } = $props();
  const update = $derived(listed.list.find((u) => u.name === "wifi-radar"));
</script>

{#if update}<AppUpdate {update} />{/if}
