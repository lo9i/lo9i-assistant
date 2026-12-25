<script lang="ts">
  import Layers from "@lucide/svelte/icons/layers";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import type { BackgroundItem } from "$lib/api/types";
  import { summary, working } from "$lib/chat/backgroundWork";
  import { t } from "$lib/i18n.svelte";

  // In the status bar: how many things the conversation has running in the background ("3 running"), which shows or
  // hides the panel listing them. Not there while it has none.
  type Props = { items: BackgroundItem[]; open: boolean; ontoggle: () => void };
  let { items, open, ontoggle }: Props = $props();
  const label = $derived(summary(items));
  const action = $derived(open ? t("backgroundWork.hide") : t("backgroundWork.show"));
</script>

{#if items.length}
  <button type="button" class="btn btn--ghost btn--sm" aria-pressed={open} aria-label="{action}: {label}" title={action} onclick={ontoggle}>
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
