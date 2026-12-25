<script lang="ts">
  import type { Snippet } from "svelte";
  import { panelWidth, panelWidths } from "$lib/panelWidths.svelte";
  import PanelDivider from "./PanelDivider.svelte";

  // The panel at the right of the chat, in ChatPanel's row, which RightPanel fills. The divider before it drags it wider
  // or narrower, its width kept under `name`; its header holds what `header` gives.
  type Props = {
    name: string;
    label: string;
    /** Shows something that needs more room than its list. */
    wide?: boolean;
    /** Without room beside the chat: above it. */
    stacked?: boolean;
    header: Snippet;
    children: Snippet;
  };
  let { name, label, wide = false, stacked = false, header, children }: Props = $props();
  const width = $derived(panelWidth(name));
</script>

{#if !stacked}<PanelDivider {name} />{/if}
<aside
  class="panel surface--glass"
  class:wide
  class:stacked
  class:sized={width !== undefined}
  class:resizing={panelWidths.dragging === name}
  style:--chosen-width={width}
  aria-label={label}
>
  <header>{@render header()}</header>
  {@render children()}
</aside>

<style>
  .panel {
    display: flex;
    flex-direction: column;
    gap: 8px;
    /* When there isn't room for both, it gives way before the chat (which keeps its least, ChatPanel). */
    width: 340px;
    flex: 0 1 auto;
    min-width: 260px;
    overflow: hidden;
    min-height: 0;
    height: 100%;
    padding: 10px 8px;
    transition: width 0.15s ease;
  }
  /* What it opens (a file's text) needs more room than its list. */
  .panel.wide {
    width: min(50%, 720px);
  }
  /* Dragged to a width of its own: that one, the chat keeping some room whatever the window. */
  .panel.sized {
    width: var(--chosen-width);
    max-width: calc(100% - 320px);
  }
  .panel.resizing {
    transition: none;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    padding: 0 0 0 4px;
    color: var(--color-text-muted);
  }
  /* Above the chat, which keeps most of the height. */
  .panel.stacked {
    order: -1;
    flex: none;
    width: 100%;
    max-width: none;
    height: auto;
    max-height: 35%;
  }
  .panel.stacked.wide {
    max-height: 50%;
  }
</style>
