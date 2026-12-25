<script lang="ts">
  import Layers from "@lucide/svelte/icons/layers";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import { summary, working, type Card } from "$lib/chat/backgroundWork";
  import { t } from "$lib/i18n.svelte";

  // In the status bar while the side panel is closed: how many things the conversation has in the background
  // ("3 running"), which opens the panel again. Not there while it has none.
  type Props = { items: Pick<Card, "status">[]; onopen: () => void };
  let { items, onopen }: Props = $props();
  const label = $derived(summary(items));
</script>

{#if items.length}
  <button
    type="button"
    class="btn btn--ghost btn--sm"
    aria-label="{t('backgroundWork.show')}: {label}"
    title={t("backgroundWork.show")}
    onclick={onopen}
  >
    {#if items.some(working)}<LoaderCircle size={13} class="spin" />{:else}<Layers size={13} />{/if}
    <span>{label}</span>
  </button>
{/if}

<style>
  /* As the Files button beside it (ChatFooter): tight around its label, and it keeps its size. */
  button {
    flex: none;
    padding: 4px 6px;
  }
  button :global(.spin) {
    animation: spin 1s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    button :global(.spin) {
      animation: none;
    }
  }
</style>
