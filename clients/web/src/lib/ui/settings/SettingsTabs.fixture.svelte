<script lang="ts">
  // A Settings page with one card, for SettingsTabs.svelte.test.ts.
  import { showsOnAsk } from "$lib/settingsShown";
  import SettingsTabs from "./SettingsTabs.svelte";

  let { tab, tells }: { tab: string; tells: string } = $props();
  showsOnAsk(() => tells);
</script>

<SettingsTabs active={tab} />
