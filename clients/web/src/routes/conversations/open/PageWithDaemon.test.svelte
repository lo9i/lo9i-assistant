<!-- The sidebar and the page inside the app's context, as the layout gives it, for page.svelte.test.ts. -->
<script lang="ts">
  import { provideDaemon, type Daemon } from "$lib/daemon.svelte";
  import Sidebar from "$lib/ui/Sidebar.svelte";
  import Page from "./+page.svelte";

  let { daemon }: { daemon: Daemon } = $props();
  // svelte-ignore state_referenced_locally
  provideDaemon(daemon);
</script>

<Sidebar name="lo9i" />
<main><Page /></main>
