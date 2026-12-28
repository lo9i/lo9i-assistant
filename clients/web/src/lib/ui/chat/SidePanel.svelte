<script lang="ts">
  import type { Snippet } from "svelte";
  import { t } from "$lib/i18n.svelte";
  import { panelWidth, panelWidths } from "$lib/panelWidths.svelte";
  import CollapseButton from "../CollapseButton.svelte";
  import PanelDivider from "./PanelDivider.svelte";

  // The panel at the right of the chat, in ChatPanel's row, which RightPanel fills. The divider before it drags it wider
  // or narrower, its width kept under `name`; its header holds the button that collapses it, as the sidebar's,
  // then what `header` gives. Collapsed, it's a strip with only `rail`, whose icons expand it: at the right, or a bar above the chat.
  type Props = {
    name: string;
    label: string;
    /** Shows something that needs more room than its list. */
    wide?: boolean;
    /** Without room beside the chat: above it. */
    stacked?: boolean;
    collapsed: boolean;
    oncollapse: () => void;
    header: Snippet;
    /** In place of the header's, while it's collapsed. */
    rail: Snippet;
    children: Snippet;
  };
  let { name, label, wide = false, stacked = false, collapsed, oncollapse, header, rail, children }: Props = $props();
  const width = $derived(panelWidth(name));
</script>

{#if !stacked && !collapsed}<PanelDivider {name} />{/if}
<aside
  class="panel surface--glass"
  class:wide
  class:stacked
  class:strip={collapsed}
  class:sized={width !== undefined}
  class:resizing={panelWidths.dragging === name}
  style:--chosen-width={width}
  aria-label={label}
>
  <header>
    {#if collapsed}
      {@render rail()}
    {:else}
      <CollapseButton
        edge={stacked ? "top" : "right"}
        {collapsed}
        label={t("sidePanel.collapse")}
        tip={stacked ? "below" : "left"}
        onclick={oncollapse}
      />
      {@render header()}
    {/if}
  </header>
  {@render children()}
</aside>

<style>
  .panel {
    display: flex;
    flex-direction: column;
    gap: 8px;
    /* When there isn't room for both, it gives way before the chat (which keeps its least, ChatPanel). */
    width: 306px;
    flex: 0 1 auto;
    min-width: 234px;
    overflow: hidden;
    min-height: 0;
    height: 100%;
    padding: 10px 8px;
    transition: width 0.15s ease;
  }
  /* What it opens (a file's text) needs more room than its list. */
  .panel.wide {
    width: min(45%, 648px);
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
    margin: 0 -8px;
    padding: 0 8px 7px 12px;
    border-bottom: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
    color: var(--color-text-muted);
  }
  /* Collapsed: as wide as the sidebar's strip, its icons one under another. */
  .panel.strip {
    flex: none;
    width: 40px;
    min-width: 0;
  }
  .strip header {
    flex-direction: column;
    justify-content: flex-start;
    margin: 0;
    padding: 0;
    border-bottom: 0;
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
  .panel.stacked.strip {
    width: 100%;
    padding-block: 4px;
  }
  .stacked.strip header {
    flex-direction: row;
    padding-left: 4px;
  }
</style>
