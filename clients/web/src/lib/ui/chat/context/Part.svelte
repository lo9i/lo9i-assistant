<script lang="ts" module>
  import { SvelteMap } from "svelte/reactivity";

  // Reactive, so `open` follows the user's click too: else a refresh sets it back to the value it had before.
  const remembered = new SvelteMap<string, boolean>();
</script>

<script lang="ts">
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import type { Snippet } from "svelte";

  type Props = {
    label: string;
    /** Beside the label: a count, a source. */
    meta?: string;
    open?: boolean;
    /** Shown as it is, in a monospace block; else `children`. */
    text?: string;
    children?: Snippet;
  };
  let { label, meta = "", open = false, text, children }: Props = $props();

  // Which parts the user opened or closed, by label, kept across reloads: the context is read again
  // after every turn, and an opened part shouldn't close by itself then.
  const key = $derived(label);
  const isOpen = $derived(remembered.get(key) ?? open);
</script>

<details class="part" open={isOpen} ontoggle={(e) => remembered.set(key, (e.currentTarget as HTMLDetailsElement).open)}>
  <summary>
    <span class="chevron"><ChevronRight size={12} /></span>
    <span class="label">{label}</span>
    {#if meta}<span class="meta">{meta}</span>{/if}
  </summary>
  {#if text !== undefined}<pre>{text}</pre>{:else if children}<div class="inner">{@render children()}</div>{/if}
</details>

<style>
  .part {
    border: 1px solid var(--color-border);
    border-radius: var(--radius-md);
  }
  summary {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 6px 8px;
    cursor: pointer;
    list-style: none;
    font-size: var(--font-size-sm);
  }
  summary::-webkit-details-marker {
    display: none;
  }
  summary:hover {
    background: var(--color-bg-hover-ghost);
  }
  .chevron {
    display: inline-flex;
    color: var(--color-text-muted);
    transition: transform 0.12s ease;
  }
  .part[open] > summary .chevron {
    transform: rotate(90deg);
  }
  .label {
    font-weight: 500;
  }
  .meta {
    margin-left: auto;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  pre,
  .inner {
    margin: 0;
    padding: 8px 10px;
    border-top: 1px solid var(--color-border);
  }
  pre {
    max-height: 320px;
    overflow: auto;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-family: var(--font-mono);
    font-size: var(--font-size-xs);
    line-height: 1.5;
  }
</style>
