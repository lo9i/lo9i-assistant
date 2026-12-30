<script lang="ts">
  import { resolve } from "$app/paths";
  import ArrowDown from "@lucide/svelte/icons/arrow-down";
  import ArrowUp from "@lucide/svelte/icons/arrow-up";
  import ChevronDown from "@lucide/svelte/icons/chevron-down";
  import ExternalLink from "@lucide/svelte/icons/external-link";
  import GripVertical from "@lucide/svelte/icons/grip-vertical";
  import Maximize2 from "@lucide/svelte/icons/maximize-2";
  import Minimize2 from "@lucide/svelte/icons/minimize-2";
  import Pencil from "@lucide/svelte/icons/pencil";
  import Trash from "@lucide/svelte/icons/trash-2";
  import type { Snippet } from "svelte";
  import type { HomeCard, PluginIcon as Icon } from "$lib/api/types";
  import { MAX_COLUMNS as MAX, type Placed, cardColumns, itemWhen, linked, pulledColumns } from "$lib/home";
  import { t } from "$lib/i18n.svelte";
  import { pageHref } from "$lib/pages";
  import { pluginLabel } from "$lib/plugins";
  import PluginIcon from "../PluginIcon.svelte";

  type Props = {
    card: HomeCard;
    // The width saved for it (0 for automatic), the one last asked for while a save is on its way.
    columns: number;
    // Folded down to its header; full screen it shows whole.
    collapsed: boolean;
    // Where it is on the page now (`masonry`); null full screen.
    place: Placed | null;
    // The columns the page has now.
    available: number;
    // Its height as drawn, which the page places it by.
    height?: number;
    // The icon of the plugin it reads first; none when that isn't installed.
    icon?: Icon | null;
    // YYYY-MM-DD, to say when each item is.
    today: string;
    refreshing: boolean;
    first: boolean;
    last: boolean;
    onedit: () => void;
    ondelete: () => void;
    onmove: (by: -1 | 1) => void;
    onresize: (columns: number) => void;
    oncollapse: (collapsed: boolean) => void;
    /** Shown full screen: over the page, without the tools that place it. */
    maximized?: boolean;
    onmaximize: () => void;
    /** Dragging its header moves it; the page takes the drop anywhere on its grid. */
    ondragstart?: (e: DragEvent) => void;
    /** Where a card being dragged would go: right above it, right under it, or elsewhere. */
    drop?: "before" | "after" | null;
    /** What it shows instead of its result's items (the Conversations and Open loops cards, drawn live). */
    children?: Snippet;
  };
  let {
    card,
    columns,
    collapsed,
    place,
    available,
    height = $bindable(0),
    icon = null,
    today,
    refreshing,
    first,
    last,
    onedit,
    ondelete,
    onmove,
    onresize,
    oncollapse,
    maximized = false,
    onmaximize,
    ondragstart,
    drop = null,
    children,
  }: Props = $props();
  const result = $derived(card.result);
  const folded = $derived(collapsed && !maximized);
  const foldLabel = $derived(t(collapsed ? "home.expand" : "home.collapse", { title: card.section.title }));
  const items = $derived(result?.items ?? []);
  const timed = $derived(items.some((item) => itemWhen(item, today)));

  let element = $state<HTMLElement>();
  // The columns it takes while its right edge is dragged; null when it isn't.
  let dragged = $state<number | null>(null);
  const settled = $derived(Math.min(cardColumns({ columns }, items), available));
  const span = $derived(dragged ?? settled);
  // One dragged wider moves left rather than past the page's columns.
  const column = $derived(place && dragged !== null ? Math.max(1, Math.min(place.column, available - dragged + 1)) : place?.column);
  // Which ways its edge can go.
  const way = $derived(span === 1 ? "wider" : span >= Math.min(available, MAX) ? "narrower" : "both");
  const hint = $derived(t(way === "wider" ? "home.dragWider" : way === "narrower" ? "home.dragNarrower" : "home.dragHint"));
  // Where its edge was taken, and its columns then.
  let taken = { x: 0, from: 1 };

  function startDrag(e: PointerEvent & { currentTarget: HTMLElement }): void {
    if (e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    taken = { x: e.clientX, from: settled };
    dragged = settled;
  }

  function drag(e: PointerEvent): void {
    const parent = element?.parentElement;
    if (dragged === null || !parent) return;
    const style = getComputedStyle(parent);
    const width = parseFloat(style.gridTemplateColumns);
    dragged = pulledColumns(taken.from, e.clientX - taken.x, width, parseFloat(style.columnGap) || 0, available);
  }

  function endDrag(): void {
    if (dragged !== null) resize(dragged);
    dragged = null;
  }

  function resizeBy(e: KeyboardEvent): void {
    const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!by) return;
    e.preventDefault();
    resize(settled + by);
  }

  /** Pressing the chevron with the mouse moving a little would drag the card by its header. */
  function dontDrag(e: DragEvent): void {
    e.preventDefault();
    e.stopPropagation();
  }

  function resize(to: number): void {
    if (to >= 1 && to <= Math.min(available, MAX) && to !== settled) onresize(to);
  }
</script>

<section
  class="card surface--glass"
  class:maximized
  class:folded
  class:drop-before={drop === "before"}
  class:drop-after={drop === "after"}
  style:grid-column={place ? `${column} / span ${dragged ?? place.span}` : undefined}
  style:grid-row={place ? `${place.row} / span ${place.rows}` : undefined}
  style:z-index={dragged !== null ? 2 : undefined}
  bind:this={element}
  bind:offsetHeight={height}
  aria-label={card.section.title}
>
  <!-- Dragging is the mouse's way to move it; its arrows do the same from the keyboard and on a phone. -->
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <header draggable={!maximized && ondragstart !== undefined} {ondragstart} class:movable={!maximized && ondragstart}>
    <h2 class="text-heading title">
      {#if !maximized && ondragstart}<span class="grip" aria-hidden="true" title={t("home.dragToMove")}><GripVertical size={14} /></span
        >{/if}
      {#if !maximized}
        <button
          class="btn btn--icon fold"
          title={foldLabel}
          aria-label={foldLabel}
          aria-expanded={!collapsed}
          draggable="true"
          ondragstart={dontDrag}
          onclick={() => oncollapse(!collapsed)}><ChevronDown size={16} /></button
        >
      {/if}
      {#if icon}<span class="plugin-icon"><PluginIcon {icon} size={18} /></span>{/if}{card.section.title}
    </h2>
    <div class="tools">
      {#if !maximized}
        <button class="btn btn--icon" title={t("home.moveUp")} aria-label={t("home.moveUp")} disabled={first} onclick={() => onmove(-1)}
          ><ArrowUp size={16} /></button
        >
        <button class="btn btn--icon" title={t("home.moveDown")} aria-label={t("home.moveDown")} disabled={last} onclick={() => onmove(1)}
          ><ArrowDown size={16} /></button
        >
      {/if}
      <button class="btn btn--icon" title={t("common.edit")} aria-label={t("home.editName", { title: card.section.title })} onclick={onedit}
        ><Pencil size={16} /></button
      >
      <button
        class="btn btn--icon"
        title={t("common.remove")}
        aria-label={t("home.removeName", { title: card.section.title })}
        onclick={ondelete}><Trash size={16} /></button
      >
      {#if result?.page}
        <a
          class="btn btn--icon"
          href={resolve("/pages/[name]", { name: result.page })}
          title={t("home.openPage", { page: pluginLabel(result.page) })}
          aria-label={t("home.openPage", { page: pluginLabel(result.page) })}><ExternalLink size={16} /></a
        >
      {/if}
      <button
        class="btn btn--icon full"
        title={maximized ? t("home.restore") : t("home.maximize")}
        aria-label={maximized ? t("home.restore") : t("home.maximize")}
        aria-pressed={maximized}
        onclick={onmaximize}
        >{#if maximized}<Minimize2 size={16} />{:else}<Maximize2 size={16} />{/if}</button
      >
    </div>
  </header>

  {#if folded}
    <!-- Only its header. -->
  {:else if children}
    {@render children()}
  {:else if !result}
    <p class="text-meta">{refreshing ? t("home.building") : t("home.notBuilt")}</p>
  {:else if result.status === "unavailable"}
    <p class="text-meta">{result.error} <a href={resolve("/plugins")}>{t("home.openPlugins")}</a></p>
  {:else}
    {#if result.status === "failed"}
      <p class="error-text small">{t("home.couldntUpdate", { error: result.error })}</p>
    {/if}
    {#if items.length}
      <ul class:stale={result.status === "failed"} class:timed>
        {#each items as item, i (i)}
          {@const { subtitle, url } = linked(item)}
          <li>
            {#if timed}<span class="when">{itemWhen(item, today)}</span>{/if}
            <span class="what">
              {#if url}
                <a class="title" href={url} target="_blank" rel="noopener noreferrer">{item.title}</a>
              {:else if item.page_path && result.page}
                <!-- Its place on the plugin's page, in the app. -->
                <a class="title" href={pageHref(resolve("/pages/[name]", { name: result.page }), item.page_path)}>{item.title}</a>
              {:else}
                <span class="title">{item.title}</span>
              {/if}
              {#if subtitle}<span class="text-label">{subtitle}</span>{/if}
            </span>
          </li>
        {/each}
      </ul>
    {:else if result.status === "ok" && !result.note}
      <p class="text-meta">{t("home.nothing")}</p>
    {/if}
    {#if result.note}<p class="text-meta">{result.note}</p>{/if}
  {/if}
  <!-- A focusable separator is a widget (ARIA's window splitter): dragged, or resized with its arrow keys. -->
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class="resize"
    class:dragging={dragged !== null}
    class:wider={way === "wider"}
    class:narrower={way === "narrower"}
    role="separator"
    aria-orientation="vertical"
    aria-label={t("home.widthOf", { title: card.section.title })}
    aria-valuemin={1}
    aria-valuemax={MAX}
    aria-valuenow={span}
    title={hint}
    tabindex="0"
    onpointerdown={startDrag}
    onpointermove={drag}
    onpointerup={endDrag}
    onpointercancel={() => (dragged = null)}
    onkeydown={resizeBy}
  ></div>
</section>

<style>
  h2.title {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  /* Beside the title, always shown, so a folded card says it is. */
  .fold {
    --btn-icon-size: 22px;
    flex: none;
    margin: -2px -4px;
    color: var(--color-text-faint);
  }
  .fold :global(svg) {
    transition: transform 0.12s ease;
  }
  .fold[aria-expanded="false"] :global(svg) {
    transform: rotate(-90deg);
  }
  .plugin-icon {
    display: inline-flex;
    color: var(--color-text-muted);
  }
  .card {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 20px;
    min-width: 0;
  }
  .card.folded {
    padding-block: 12px;
  }
  /* Over the whole app, sidebar included; dialogs still open above it. */
  .card.maximized {
    position: fixed;
    inset: 12px;
    z-index: 60;
    overflow-y: auto;
    background: var(--surface-modal-bg);
  }
  .card.maximized :global(ul) {
    max-height: none;
  }
  /* Full screen it has nothing to snap to. */
  .card.maximized .resize {
    display: none;
  }
  header.movable {
    cursor: grab;
  }
  header.movable:active {
    cursor: grabbing;
  }
  .grip {
    display: inline-flex;
    color: var(--color-text-faint);
  }
  /* Where a card being dragged goes: a bar right above or under it, in the gap between cards. */
  .card.drop-before::before,
  .card.drop-after::after {
    content: "";
    position: absolute;
    left: 0;
    right: 0;
    height: 3px;
    border-radius: 2px;
    background: color-mix(in srgb, var(--glow) 90%, transparent);
  }
  .card.drop-before::before {
    top: -10px;
  }
  .card.drop-after::after {
    bottom: -10px;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }
  .tools {
    display: flex;
    gap: 2px;
    --btn-icon-size: 28px;
  }
  /* The right edge, dragged to snap the card to more or fewer columns. */
  .resize {
    display: none;
    position: absolute;
    top: 16px;
    bottom: 16px;
    right: 0;
    width: 10px;
    cursor: ew-resize;
    touch-action: none;
  }
  /* The page places it (`place`). Home's columns are at least 320px with 16px between them, so there are two from
   656px; on a narrower page every card is one column, and there's nothing to resize. After the rule that hides it,
   which would win otherwise. */
  @container home-grid (min-width: 656px) {
    .resize {
      display: block;
    }
  }
  /* A header's height has room for a shorter grip. */
  .folded .resize {
    top: 0;
    bottom: 0;
  }
  .folded .resize::after {
    height: 20px;
  }
  .resize.wider:not(.dragging) {
    cursor: e-resize;
  }
  .resize.narrower:not(.dragging) {
    cursor: w-resize;
  }
  .resize::after {
    content: "";
    position: absolute;
    top: 50%;
    right: 3px;
    width: 4px;
    height: 32px;
    transform: translateY(-50%);
    border-radius: 2px;
    background: var(--color-border);
    opacity: 0;
    transition: opacity 0.12s ease;
  }
  .card:hover .resize::after,
  .resize:focus-visible::after,
  .resize.dragging::after {
    opacity: 1;
  }
  .resize.dragging::after,
  .resize:focus-visible::after {
    background: var(--color-accent);
  }
  /* The tools show on hover or focus, so the cards read as content. */
  @media (hover: hover) {
    .tools > :not(a) {
      opacity: 0;
      transition: opacity 0.12s ease;
    }
    .card:hover .tools > *,
    .card:focus-within .tools > *,
    .card.maximized .tools > * {
      opacity: 1;
    }
  }
  /* One column of times as wide as the longest ("Tomorrow 21:00"), so the titles line up; none when no item has
   a time. A long list scrolls past about five items, so its card doesn't tower over the others. */
  ul {
    list-style: none;
    margin: 0;
    padding: 0 4px 0 0;
    max-height: 18rem;
    overflow-y: auto;
    overscroll-behavior: contain;
    display: grid;
    grid-template-columns: 1fr;
    column-gap: 16px;
  }
  ul.timed {
    grid-template-columns: max-content 1fr;
  }
  ul.stale {
    opacity: 0.6;
  }
  li {
    display: grid;
    grid-column: 1 / -1;
    grid-template-columns: subgrid;
    padding: 8px 0;
    border-top: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
  }
  li:first-child {
    border-top: 0;
    padding-top: 0;
  }
  .when {
    white-space: nowrap;
    font-size: var(--font-size-sm);
    font-variant-numeric: tabular-nums;
    color: var(--color-text-muted);
  }
  .what {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .title {
    font-weight: 500;
  }
  a.title {
    align-self: flex-start;
    color: inherit;
    text-decoration: none;
  }
  a.title:hover,
  a.title:focus-visible {
    text-decoration: underline;
  }
  p {
    margin: 0;
  }
  .small {
    font-size: var(--font-size-sm);
  }
</style>
