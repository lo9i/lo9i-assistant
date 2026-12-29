<script lang="ts" generics="T">
  import { t } from "$lib/i18n.svelte";
  import type { PagedList } from "$lib/pagedList.svelte";

  // After a paged list's last item: scrolling near it loads the next page, one each time it's reached, and says so
  // while it does. Where the items don't fill the room there's nothing to scroll, so it's a button too.
  let { list }: { list: PagedList<T> } = $props();
  let end = $state<HTMLElement>();
  // A little before it's in sight, so the next page is usually there by the time it's reached.
  const MARGIN = 200;

  /** Whichever element scrolls the list: its card, or the page on a narrow screen. Where the end is, is read at each
   * scroll: an IntersectionObserver reports it a frame late, when a page that came already pushed it away. */
  function scrolled(e: Event): void {
    const area = e.target as Node;
    if (!end || !area.contains(end)) return;
    const bottom = area instanceof Element ? area.getBoundingClientRect().bottom : window.innerHeight;
    if (end.getBoundingClientRect().top <= bottom + MARGIN) void list.more();
  }
</script>

<!-- Scrolling doesn't bubble: caught on its way down. -->
<svelte:window onscrollcapture={scrolled} />

{#if list.error}
  <p class="end error-text">
    {list.error}
    <button class="btn btn--ghost btn--sm" onclick={() => list.reload()}>{t("app.tryAgain")}</button>
  </p>
{:else if !list.done}
  <p class="end text-meta" bind:this={end}>
    {#if list.loading}
      {t("common.loadingMore")}
    {:else}
      <button class="btn btn--ghost btn--sm" onclick={() => list.more()}>{t("common.loadMore")}</button>
    {/if}
  </p>
{/if}

<style>
  .end {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    margin: 0;
    padding: 12px 24px;
    min-height: 44px;
  }
</style>
