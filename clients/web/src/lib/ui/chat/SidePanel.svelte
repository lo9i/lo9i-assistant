<script lang="ts">
  import PanelRightClose from "@lucide/svelte/icons/panel-right-close";
  import type { Snippet } from "svelte";
  import { panelWidth, panelWidths } from "$lib/panelWidths.svelte";
  import PanelDivider from "./PanelDivider.svelte";

  // A panel at the right of the chat, in ChatPanel's row: the folder's (folder/HandedFolder) and the background work's
  // (background/BackgroundPanel). The divider before it drags it wider or narrower, its width kept under `name`; its
  // header holds what `header` gives, then the button that hides it.
  type Props = {
    name: string;
    label: string;
    hideLabel: string;
    /** Shows something that needs more room than its list. */
    wide?: boolean;
    onclose: () => void;
    header: Snippet;
    children: Snippet;
  };
  let { name, label, hideLabel, wide = false, onclose, header, children }: Props = $props();
  const width = $derived(panelWidth(name));
</script>

<PanelDivider {name} />
<aside
  class="panel surface--glass"
  class:wide
  class:sized={width !== undefined}
  class:resizing={panelWidths.dragging === name}
  style:--chosen-width={width}
  aria-label={label}
>
  <header>
    {@render header()}
    <button class="btn btn--ghost btn--icon" title={hideLabel} aria-label={hideLabel} onclick={onclose}
      ><PanelRightClose size={14} /></button
    >
  </header>
  {@render children()}
</aside>

<style>
  .panel {
    display: flex;
    flex-direction: column;
    gap: 8px;
    /* Beside the chat and the other panels: when there isn't room for all, each gives way in proportion to its width
     (the chat keeping its least, ChatPanel), and what it holds stays inside it rather than running under the next. */
    width: 300px;
    flex: 0 1 auto;
    min-width: 0;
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
    gap: 6px;
    padding: 0 0 0 8px;
    color: var(--color-text-muted);
  }
  /* Narrow, it covers the chat from the right instead of taking room beside it. */
  @media (max-width: 900px) {
    .panel,
    .panel.wide,
    .panel.sized {
      position: absolute;
      top: 0;
      right: 0;
      bottom: 0;
      z-index: var(--z-popover);
      width: min(100%, 420px);
      background: var(--surface-modal-bg);
      box-shadow: var(--shadow-popover);
    }
  }
</style>
