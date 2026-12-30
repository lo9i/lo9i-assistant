<script lang="ts">
  import type { Snippet } from "svelte";
  import type { HTMLAttributes } from "svelte/elements";
  import "$lib/card";

  // A card of the app's pages: lo9i's card (<lo9i-card>, docs/page-cards.md), right in its page's CardGrid, which moves,
  // resizes and collapses it. Its layout is kept by its `id`, so each card has one of its own that never changes.
  type Props = Omit<HTMLAttributes<HTMLElement>, "title"> & {
    id: string;
    title: string;
    sub?: string;
    /** The width it has until the user changes it, as `columns` of <lo9i-card>; one column without it. */
    columns?: "half" | "rest" | "full";
    /** Before the title. */
    icon?: Snippet;
    /** The title drawn some other way; `title` still names the card. */
    heading?: Snippet;
    /** At the right of the title bar, which stays one line whatever its width (docs/page-cards.md). How it's doing, a count, a
     * switch: always there, its words cut short when there's no room. */
    status?: Snippet;
    /** What searches in it: a button that opens it when there's no room. */
    search?: Snippet;
    /** Its buttons and other controls: in a ⋯ menu when there's no room. */
    actions?: Snippet;
    /** Its content goes from edge to edge (a table), under a line. */
    flush?: boolean;
    /** It's never taller than the window: its content scrolls inside. */
    scrolls?: boolean;
    children: Snippet;
  };
  let { id, title, sub, columns, icon, heading, status, search, actions, flush, scrolls, children, ...rest }: Props = $props();
</script>

<!-- An attribute that's there is on, whatever it says: undefined leaves it out. -->
<lo9i-card {...rest} {id} name={id} heading={title} {columns} flush={flush || undefined} scrolls={scrolls || undefined}>
  {#if icon}<span slot="icon" class="icon">{@render icon()}</span>{/if}
  {#if heading}<span slot="title">{@render heading()}</span>{/if}
  {#if sub}<p slot="sub" class="text-label">{sub}</p>{/if}
  {#if status}<div slot="actions" class="status">{@render status()}</div>{/if}
  {#if search}<div slot="actions" class="search" data-search>{@render search()}</div>{/if}
  {#if actions}<div slot="actions" class="actions">{@render actions()}</div>{/if}
  {@render children()}
</lo9i-card>

<style>
  lo9i-card {
    scroll-margin-top: 92px;
    /* What's in it is laid out by the card's width, which the user sets, not the window's (`@container card`). */
    container: card / inline-size;
    overflow-wrap: break-word;
  }
  /* Below the title bar and the settings tabs. */
  lo9i-card[scrolls] {
    max-height: calc(100dvh - var(--top-bar-height) - 72px);
  }
  lo9i-card:not([flush])::part(body) {
    gap: 16px;
  }
  /* A table wider than the card scrolls sideways. */
  lo9i-card[flush]::part(body) {
    overflow-x: auto;
  }
  lo9i-card[flush]:not([collapsed])::part(header) {
    border-bottom: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
  }
  .icon {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .status,
  .search,
  .actions {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .status {
    order: 1;
  }
  .status:not(:has(*)),
  .search:not(:has(*)),
  .actions:not(:has(*)) {
    display: none;
  }
  /* Cut short, each in its own words. */
  .status > :global(.pill) {
    display: inline-block;
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .search > :global(*) {
    flex: 1 1 auto;
  }
  /* On a phone the page scrolls, not the card. */
  @media (max-width: 900px) {
    lo9i-card[scrolls] {
      max-height: none;
    }
  }
</style>
