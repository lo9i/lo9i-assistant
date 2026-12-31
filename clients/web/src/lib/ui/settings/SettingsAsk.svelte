<script lang="ts">
  // The Ask card of a Settings page (docs/ask-card.md), the same as on plugins' pages: each tab has its own
  // conversation, and what it shows is what its cards say of themselves (lib/settingsShown.ts).
  import { shownNow } from "$lib/settingsShown";
  import AskPanel from "../pages/AskPanel.svelte";

  /** `tab` is the page's id (core/settings_pages.py), `name` its name as shown. */
  let { tab, name }: { tab: string; name: string } = $props();
</script>

<AskPanel page="settings:{tab}" about={name} getContext={async () => shownNow(name)} fixed />
