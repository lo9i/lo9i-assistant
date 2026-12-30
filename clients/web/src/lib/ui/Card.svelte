<script lang="ts">
  import type { Snippet } from "svelte";
  import type { HTMLAttributes } from "svelte/elements";
  import "$lib/card";
  import { useSettingsCards } from "$lib/settingsCards.svelte";

  // A card of Settings: lo9i's card (<lo9i-card>, docs/page-cards.md) in a fixed place, which only collapses. The daemon
  // keeps whether it is, by its `id` (lib/settingsCards.svelte.ts), so each card has one of its own that never changes.
  type Props = Omit<HTMLAttributes<HTMLElement>, "title"> & {
    id: string;
    title: string;
    sub?: string;
    /** Before the title. */
    icon?: Snippet;
    /** The title drawn some other way; `title` still names the card. */
    heading?: Snippet;
    /** At the right of the title bar: how it's doing, its buttons. */
    status?: Snippet;
    /** Its content goes from edge to edge (a table), under a line. */
    flush?: boolean;
    /** Its content scrolls inside when the page limits the card's height. */
    scrolls?: boolean;
    children: Snippet;
  };
  let { id, title, sub, icon, heading, status, flush, scrolls, children, ...rest }: Props = $props();
  const cards = useSettingsCards();

  // A link to it (Settings#voice-calls) shows what's in it, once it's known to be collapsed; the user may collapse it after.
  let followed = false;
  $effect(() => {
    if (followed || cards.waiting) return;
    followed = true;
    if (location.hash === `#${id}` && cards.collapsed(id)) void cards.collapse(id, false);
  });
</script>

<!-- An attribute that's there is on, whatever it says: undefined leaves it out. -->
<lo9i-card
  {...rest}
  {id}
  name={id}
  heading={title}
  flush={flush || undefined}
  scrolls={scrolls || undefined}
  collapsed={cards.collapsed(id) || undefined}
  waiting={cards.waiting || undefined}
  oncollapsechange={(e: CustomEvent<boolean>) => void cards.collapse(id, e.detail)}
>
  {#if icon}<span slot="icon" class="icon">{@render icon()}</span>{/if}
  {#if heading}<span slot="title">{@render heading()}</span>{/if}
  {#if sub}<p slot="sub" class="text-label">{sub}</p>{/if}
  {#if status}<div slot="actions" class="actions">{@render status()}</div>{/if}
  {@render children()}
</lo9i-card>

<style>
  lo9i-card {
    scroll-margin-top: 92px;
  }
  lo9i-card:not([flush])::part(body) {
    gap: 16px;
  }
  lo9i-card[flush] {
    /* A toolbar goes under the title before it squeezes it. */
    --card-title-room: 260px;
  }
  lo9i-card[flush]:not([collapsed])::part(header) {
    border-bottom: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
  }
  .icon {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
  }
</style>
