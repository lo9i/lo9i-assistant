<script lang="ts">
  import type { Snippet } from "svelte";

  // A side panel tab's list of cards (PanelCard), scrolling inside the panel.
  let { children }: { children: Snippet } = $props();
</script>

<ul class="cards">{@render children()}</ul>

<style>
  .cards {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    list-style: none;
    margin: 0;
    padding: 6px 0 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
    border-top: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
  }
</style>
