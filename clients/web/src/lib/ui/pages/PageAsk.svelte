<script lang="ts">
  // The Ask card of a plugin's page, in its frame: the page only says it can be asked about and what it shows
  // (lib/askCard.ts); the card is the app's (AskPanel).
  import { askPage, offered } from "$lib/askCard";
  import { pagesOrigin } from "$lib/pages";
  import { pluginLabel } from "$lib/plugins";
  import AskPanel from "./AskPanel.svelte";

  /** `frame` is the page's, `plugin` whose it is: another plugin's page gets another card (routes/pages/[name]). */
  let { plugin, frame }: { plugin: string; frame: HTMLIFrameElement | null } = $props();

  let offer = $state<{ about: string } | null>(null);
  const about = $derived(offer && (offer.about || pluginLabel(plugin)));

  function onmessage(event: MessageEvent): void {
    const heard = offered(event, frame?.contentWindow, pagesOrigin(window.location));
    if (heard) offer = heard === "gone" ? null : heard;
  }

  async function getContext(): Promise<string> {
    const page = frame?.contentWindow;
    return page && offer ? await askPage(page, pagesOrigin(window.location), window) : "";
  }
</script>

<svelte:window {onmessage} />

<AskPanel page={plugin} {about} {getContext} />
