<script lang="ts">
  import type { Snippet } from "svelte";
  import X from "@lucide/svelte/icons/x";
  import { t } from "$lib/i18n.svelte";

  type Props = {
    title: string;
    description?: string;
    /** Esc and × close it. */
    onclose: () => void;
    children: Snippet;
  };
  let { title, description, onclose, children }: Props = $props();

  // From the page's body, as Modal: a glass card's backdrop filter would hold the fixed sheet inside itself.
  function portal(node: HTMLElement): { destroy: () => void } {
    document.body.appendChild(node);
    node.focus();
    return { destroy: () => node.remove() };
  }
</script>

<svelte:window onkeydown={(e) => e.key === "Escape" && onclose()} />

<div class="sheet" role="dialog" aria-label={title} tabindex="-1" use:portal>
  <header>
    <div>
      <h2>{title}</h2>
      {#if description}<p class="text-meta">{description}</p>{/if}
    </div>
    <button class="btn btn--ghost btn--icon btn--sm" aria-label={t("common.close")} title={t("common.close")} onclick={onclose}>
      <X size={16} />
    </button>
  </header>
  <div class="body">{@render children()}</div>
</div>

<style>
  .sheet {
    position: fixed;
    top: 8px;
    right: 8px;
    bottom: 8px;
    z-index: var(--z-modal);
    width: min(440px, calc(100vw - 16px));
    display: flex;
    flex-direction: column;
    border-radius: var(--radius-lg);
    border: 1px solid var(--surface-glass-border);
    background: var(--surface-modal-bg);
    backdrop-filter: var(--surface-glass-blur);
    box-shadow: var(--shadow-modal);
    outline: none;
    animation: slide 0.14s ease;
  }
  @keyframes slide {
    from {
      transform: translateX(12px);
      opacity: 0;
    }
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    padding: 14px 14px 10px 16px;
    border-bottom: 1px solid var(--color-border);
  }
  h2 {
    margin: 0;
    font-size: 15px;
    font-weight: 600;
  }
  header p {
    margin: 2px 0 0;
  }
  .body {
    flex: 1;
    overflow-y: auto;
    padding: 10px 12px 14px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
</style>
