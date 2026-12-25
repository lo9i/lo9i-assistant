<script lang="ts">
  import type { Snippet } from "svelte";

  // `badge` goes beside the title. `flush`: the edges of the conversation pages, 10px after the sidebar and 8px from the right.
  let { title, badge, actions, flush = false }: { title: string; badge?: Snippet; actions?: Snippet; flush?: boolean } = $props();
  let scrolled = $state(false);
</script>

<svelte:window onscroll={() => (scrolled = window.scrollY > 4)} />

<header class="topbar" class:scrolled>
  <div class="inner" class:flush>
    <div class="title">
      <h1>{title}</h1>
      {@render badge?.()}
    </div>
    {#if actions}<div class="actions">{@render actions()}</div>{/if}
  </div>
</header>

<style>
  .topbar {
    position: sticky;
    top: 0;
    z-index: 20;
  }
  .topbar::before {
    content: "";
    position: absolute;
    inset: 0 0 -36px;
    background: color-mix(in srgb, var(--color-bg-page) 30%, transparent);
    backdrop-filter: blur(18px);
    mask-image: linear-gradient(to bottom, #000 0 70%, transparent);
    opacity: 0;
    transition: opacity 0.2s ease;
    pointer-events: none;
  }
  .scrolled::before {
    opacity: 1;
  }
  .inner {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    min-height: var(--top-bar-height);
    padding: 8px 16px 0;
    max-width: 1600px;
    margin: 0 auto;
  }
  .inner.flush {
    padding: 8px 8px 0 10px;
    max-width: none;
  }
  .title {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
  }
  h1 {
    min-width: 0;
    margin: 0 0 0 5px;
    font-size: var(--font-size-xl);
    font-weight: 600;
    letter-spacing: -0.01em;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .actions {
    flex: none;
    display: flex;
    align-items: center;
    gap: 16px;
  }
  @media (max-width: 680px) {
    h1 {
      font-size: var(--font-size-lg);
    }
  }
</style>
