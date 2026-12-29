<script lang="ts">
  import { onMount, tick } from "svelte";
  import X from "@lucide/svelte/icons/x";
  import { t } from "$lib/i18n.svelte";
  import type { FolderAsked } from "$lib/pages";
  import HandedFolder from "../chat/folder/HandedFolder.svelte";

  // The folder a plugin's page asked to show (docs/page-folder.md): the folder panel of a conversation, its tree and its
  // editor, drawn by the app over the page as the Ask card is, so the page's scripts reach nothing in it.
  type Props = { asked: FolderAsked; onclose: () => void };
  let { asked, onclose }: Props = $props();
  let panel = $state<HTMLElement>();
  let folder = $state<HandedFolder>();
  let picked = $state<string | null>(null);

  onMount(() => void tick().then(() => panel?.focus()));

  /** Goes on with `act`, asking first when it would lose edits. */
  export function leave(act: () => void): void {
    folder?.leave(act);
  }

  /** Esc closes it from inside it, but in the editor, whose own it is. */
  function onkeydown(event: KeyboardEvent): void {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    if (event.target instanceof Element && event.target.closest(".cm-editor")) return;
    leave(onclose);
  }
</script>

<div class="layer">
  <!-- svelte-ignore a11y_no_noninteractive_element_interactions: Esc closes it, as × does -->
  <div
    class="panel"
    class:wide={picked !== null}
    role="dialog"
    aria-label={t("handedFolder.title")}
    tabindex="-1"
    bind:this={panel}
    {onkeydown}
  >
    <header>
      <h2>{t("handedFolder.title")}</h2>
      <button
        class="btn btn--ghost btn--icon btn--sm"
        aria-label={t("common.close")}
        title={t("common.close")}
        onclick={() => leave(onclose)}><X size={16} /></button
      >
    </header>
    <HandedFolder bind:this={folder} threadId="" handoff={null} folder={asked.folder} open={asked.path} bind:picked />
  </div>
</div>

<style>
  /* Over the page and its Ask card; the page keeps its size and the clicks beside the panel. */
  .layer {
    position: absolute;
    inset: 0;
    overflow: hidden;
    pointer-events: none;
  }
  .panel {
    position: absolute;
    top: 8px;
    right: 8px;
    bottom: 8px;
    width: min(400px, calc(100% - 16px));
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 10px 8px;
    border: 1px solid var(--surface-glass-border);
    border-radius: var(--radius-lg);
    background: var(--surface-modal-bg);
    backdrop-filter: var(--surface-glass-blur);
    box-shadow: var(--shadow-modal);
    outline: none;
    pointer-events: auto;
    transition: width 0.15s ease;
  }
  /* A file needs more room than the tree. */
  .panel.wide {
    width: min(860px, calc(100% - 16px));
  }
  @media (prefers-reduced-motion: reduce) {
    .panel {
      transition: none;
    }
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 0 0 8px;
  }
  h2 {
    margin: 0;
    font-size: var(--font-size-sm);
    font-weight: 600;
  }
</style>
