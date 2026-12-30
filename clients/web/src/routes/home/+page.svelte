<script lang="ts">
  import { onMount } from "svelte";
  import CircleAlert from "@lucide/svelte/icons/circle-alert";
  import House from "@lucide/svelte/icons/house";
  import Plus from "@lucide/svelte/icons/plus";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import RotateCcw from "@lucide/svelte/icons/rotate-ccw";
  import { DaemonUnavailableError } from "$lib/api/errors";
  import type { HomeCard, HomePage, HomeSection } from "$lib/api/types";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { restoresOnEscape, toggled } from "$lib/fullScreen";
  import {
    CONVERSATIONS,
    cardColumns,
    columnsThatFit,
    dayOf,
    droppedAt,
    masonry,
    moved,
    movedBefore,
    updatedLabel,
    whileVisible,
    withCollapsed,
    withColumns,
    withCoded,
    withSection,
    withoutSection,
  } from "$lib/home";
  import { t } from "$lib/i18n.svelte";
  import { LOOPS } from "$lib/homeLoops";
  import { HomeSaves } from "$lib/homeSaves.svelte";
  import { describe } from "$lib/notices";
  import { installedIcon } from "$lib/pluginIcons";
  import Confirm from "$lib/ui/Confirm.svelte";
  import EmptyState from "$lib/ui/EmptyState.svelte";
  import HomeConversations from "$lib/ui/home/HomeConversations.svelte";
  import HomeLoops from "$lib/ui/home/HomeLoops.svelte";
  import SectionCard from "$lib/ui/home/SectionCard.svelte";
  import SectionEditor from "$lib/ui/home/SectionEditor.svelte";
  import TopBar from "$lib/ui/TopBar.svelte";

  // Home (core/home/): each section the assistant built from the plugins, as it was last saved. Showing it starts a
  // refresh in the background (the daemon skips it when the last one is under ten minutes old, today), and while
  // it's visible the daemon refreshes it every half hour; each section shows its new result as it's saved (a
  // `home` event).
  const { client, hub, notices } = useDaemon();
  const home = resource((c) => c.home.get(), ["home"]);
  const servers = resource((c) => c.mcp.servers(), ["mcp"]);
  const plugins = $derived((servers.data ?? []).filter((s) => s.transport !== "none").map((s) => s.name));
  // Those that list their day for lo9i, whose section shows that list without the model.
  const listing = $derived((servers.data ?? []).filter((s) => s.lists_today).map((s) => s.name));
  const sections = $derived(home.data?.cards.map((c) => c.section) ?? []);
  const refreshing = $derived(home.data?.refreshing ?? false);
  // Moving, removing and saving a section build on the list last asked for, so quick clicks add up.
  const saves = new HomeSaves(async (next) => show(await client.home.saveSections(next)));
  // Each card's width and whether it's folded as last asked for, so one just changed doesn't spring back while its save
  // is on its way.
  const latest = $derived(new Map(saves.latest(sections).map((s) => [s.id, s])));
  // The grid's columns as laid out now (read again as its width changes), each card's height as measured, and where
  // each card goes in them: in the saved order, each right under the card above it (masonry), so short cards leave no
  // hole below them.
  // The space between cards, as the grid's column gap.
  const GAP = 16;

  let grid = $state<HTMLElement>();
  let gridWidth = $state(0);
  const available = $derived(columnsThatFit(gridWidth, GAP));
  const heights = $state<Record<string, number>>({});
  const placed = $derived(
    masonry(home.data?.cards.map(asked) ?? [], home.data?.cards.map((c) => heights[c.section.id ?? ""] ?? 0) ?? [], available, GAP),
  );

  function asked(card: HomeCard): number {
    return cardColumns({ columns: (latest.get(card.section.id) ?? card.section).columns }, card.result?.items ?? []);
  }

  // The clock the labels read, moved on every minute so "Updated" and the days stay right.
  let now = $state(new Date());
  const today = $derived(dayOf(now));

  // The section being edited: null for a new one; undefined when the editor is closed.
  let editing = $state<HomeSection | null | undefined>(undefined);
  let editError = $state("");
  let removing = $state<HomeSection | null>(null);
  let resetting = $state(false);
  // The card shown full screen, by its section's id; its button or Esc gives the page back.
  let maximized = $state<string | null>(null);
  const shownFull = $derived(home.data?.cards.find((c) => c.section.id === maximized) ?? null);
  // The card being dragged to another place, and where it would go.
  let dragged: string | null = null;
  let mark = $state<{ id: string; after: boolean } | null>(null);

  let visible = false;

  onMount(() => {
    const stop = whileVisible(document, shown, () => {
      visible = false;
      void inBackground(() => client.home.unwatch());
    });
    // A restarted daemon has forgotten that this tab shows Home.
    const reconnected = hub.onReconnect(() => visible && shown());
    const tick = setInterval(() => (now = new Date()), 60_000);
    return () => {
      reconnected();
      stop();
      clearInterval(tick);
    };
  });

  function shown(): void {
    visible = true;
    now = new Date();
    void inBackground(() => client.home.watch());
    void inBackground(async () => show(await client.home.refresh(false)));
  }

  // What showing Home does on its own: while the daemon can't be reached the banner says so, and it's done again
  // once the daemon is back (onReconnect), so only other errors are reported.
  async function inBackground(request: () => Promise<void>): Promise<void> {
    try {
      await request();
    } catch (e) {
      if (!(e instanceof DaemonUnavailableError)) notices.report(e);
    }
  }

  function show(page: HomePage): void {
    home.data = page;
  }

  async function refresh(): Promise<void> {
    try {
      show(await client.home.refresh(true));
    } catch (e) {
      notices.report(e);
    }
  }

  // The daemon builds the new and changed sections in the background.
  async function saveEdited(section: HomeSection): Promise<void> {
    try {
      await saves.send(withSection(saves.latest(sections), section));
      editing = undefined;
    } catch (e) {
      editError = describe(e);
    }
  }

  async function change(edit: (latest: HomeSection[]) => HomeSection[]): Promise<void> {
    try {
      await saves.send(edit(saves.latest(sections)));
    } catch (e) {
      notices.report(e);
    }
  }

  function remove(section: HomeSection): void {
    removing = null;
    void change((latest) => withoutSection(latest, section.id ?? ""));
  }

  async function reset(): Promise<void> {
    resetting = false;
    try {
      show(await client.home.resetSections());
    } catch (e) {
      notices.report(e);
    }
  }

  function edit(section: HomeSection | null): void {
    editError = "";
    editing = section;
  }

  // Built in, they can be removed; the editor of a new section offers them back.
  const offers = $derived(
    [
      { id: CONVERSATIONS, title: t("homeConversations.title"), text: t("homeConversations.offer") },
      { id: LOOPS, title: t("homeLoops.title"), text: t("homeLoops.offer") },
    ]
      .filter((card) => !sections.some((s) => s.id === card.id))
      .map(({ id, title, text }) => ({ id, text, add: () => addCoded(id, title) })),
  );
  async function addCoded(id: string, title: string): Promise<void> {
    editing = undefined;
    await change((latest) => withCoded(latest, id, title));
  }

  function keydown(e: KeyboardEvent): void {
    if (maximized !== null && restoresOnEscape(e, document)) maximized = null;
  }

  function dragStart(e: DragEvent, id: string): void {
    if (!e.dataTransfer) return;
    dragged = id;
    // Some browsers drag only what carries data.
    e.dataTransfer.setData("application/x-lo9i-home-card", id);
    e.dataTransfer.effectAllowed = "move";
    const whole = (e.currentTarget as HTMLElement).closest("section");
    if (whole) e.dataTransfer.setDragImage(whole, 16, 16);
  }

  function dragEnd(): void {
    dragged = null;
    mark = null;
  }

  /** Where the dragged card would go if dropped where the pointer is: anywhere on the grid, a card or the space
   * below one, since masonry leaves room under short columns. The card is held by its header 16px from its corner
   * (`setDragImage`), so its corner lands that far up and left of the pointer, and it goes in the order where
   * masonry lays it closest to there. */
  function dropAt(e: DragEvent, card: string): ReturnType<typeof droppedAt> | null {
    if (!grid || !home.data) return null;
    const box = grid.getBoundingClientRect();
    const track = parseFloat(getComputedStyle(grid).gridTemplateColumns.split(" ")[0]) || box.width;
    const cards = home.data.cards;
    return droppedAt(
      cards.map((c) => c.section.id ?? ""),
      cards.map(asked),
      cards.map((c) => heights[c.section.id ?? ""] ?? 0),
      available,
      GAP,
      card,
      { column: Math.floor(Math.max(0, e.clientX - 16 - box.left) / (track + GAP)) + 1, row: Math.round(e.clientY - 16 - box.top) + 1 },
    );
  }

  function dragOver(e: DragEvent): void {
    if (dragged === null) return;
    e.preventDefault();
    mark = dropAt(e, dragged)?.mark ?? null;
  }

  function drop(e: DragEvent): void {
    const card = dragged;
    if (card === null) return;
    e.preventDefault();
    const at = dropAt(e, card);
    dragEnd();
    if (at) void change((latest) => movedBefore(latest, card, at.before));
  }

  function dropMark(id: string): "before" | "after" | null {
    return mark?.id === id ? (mark.after ? "after" : "before") : null;
  }
</script>

<svelte:window onkeydown={keydown} ondragend={dragEnd} />

{#snippet sectionCard(card: HomeCard, i: number, full: boolean)}
  {@const id = card.section.id ?? ""}
  <SectionCard
    {card}
    columns={(latest.get(card.section.id) ?? card.section).columns}
    collapsed={(latest.get(card.section.id) ?? card.section).collapsed}
    place={full ? null : (placed[i] ?? null)}
    {available}
    bind:height={() => heights[id] ?? 0, (h) => !full && (heights[id] = h)}
    icon={installedIcon(servers.data, card.section.plugins[0] ?? "")}
    {today}
    {refreshing}
    first={i === 0}
    last={i === (home.data?.cards.length ?? 0) - 1}
    onedit={() => edit(card.section)}
    ondelete={() => (removing = card.section)}
    onmove={(by) => change((latest) => moved(latest, id, by))}
    onresize={(columns) => change((latest) => withColumns(latest, id, columns))}
    oncollapse={(collapsed) => change((latest) => withCollapsed(latest, id, collapsed))}
    maximized={full}
    onmaximize={() => (maximized = toggled(maximized, id))}
    ondragstart={(e) => dragStart(e, id)}
    drop={full ? null : dropMark(id)}
    children={id === CONVERSATIONS ? conversations : id === LOOPS ? openLoops : undefined}
  />
{/snippet}

{#snippet conversations()}
  <HomeConversations />
{/snippet}

{#snippet openLoops()}
  <HomeLoops {today} />
{/snippet}

<TopBar title={t("nav.home")}>
  {#snippet actions()}
    {#if home.data?.updated_at}<span class="text-meta hide-narrow">{updatedLabel(home.data.updated_at, now)}</span>{/if}
    <button class="btn btn--ghost" onclick={() => edit(null)}><Plus size={16} /><span class="hide-narrow">{t("homePage.add")}</span></button
    >
    <button class="btn btn--primary" disabled={refreshing} onclick={refresh}>
      <span class="icon" class:spinning={refreshing}><RefreshCw size={16} /></span><span class="hide-narrow"
        >{refreshing ? t("homePage.refreshing") : t("common.refresh")}</span
      >
    </button>
  {/snippet}
</TopBar>

<div class="screen">
  {#if home.error && !home.data}
    <section class="surface--glass">
      <EmptyState icon={CircleAlert} title={t("homePage.couldntLoad")} text={home.error} />
    </section>
  {:else if home.data === undefined}
    <p class="text-meta">{t("common.loading")}</p>
  {:else if home.data.cards.length === 0}
    <section class="surface--glass">
      <EmptyState icon={House} title={t("homePage.none")} text={t("homePage.noneHint")} />
    </section>
  {:else}
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="grid" bind:this={grid} bind:clientWidth={gridWidth} ondragover={dragOver} ondrop={drop}>
      {#each home.data.cards as card, i (card.section.id)}
        {@render sectionCard(card, i, false)}
      {/each}
    </div>
    <!-- Outside the grid, whose container query would hold a fixed card inside it. -->
    {#if shownFull}
      {@render sectionCard(shownFull, home.data.cards.indexOf(shownFull), true)}
    {/if}
  {/if}
  <footer class="text-meta">
    {t("homePage.footer")}
    <button class="btn btn--ghost btn--sm" onclick={() => (resetting = true)}><RotateCcw size={14} />{t("homePage.builtIn")}</button>
  </footer>
</div>

{#if editing !== undefined}
  <SectionEditor
    section={editing}
    {plugins}
    {listing}
    error={editError}
    onsave={saveEdited}
    onclose={() => (editing = undefined)}
    offers={editing === null ? offers : []}
  />
{/if}

{#if removing}
  {@const section = removing}
  <Confirm
    title={t("homePage.removeTitle", { title: section.title })}
    text={t("homePage.removeText")}
    action={t("common.remove")}
    onanswer={(yes) => (yes ? remove(section) : (removing = null))}
  />
{/if}

{#if resetting}
  <Confirm
    title={t("homePage.resetTitle")}
    text={t("homePage.resetText")}
    action={t("prompt.resetAction")}
    onanswer={(yes) => (yes ? reset() : (resetting = false))}
  />
{/if}

<style>
  .screen {
    display: flex;
    flex-direction: column;
    gap: 16px;
    padding: 0 16px 16px;
    max-width: 1600px;
    margin: 0 auto;
  }
  /* Its width is what the cards ask about to show their resize handle (SectionCard). Its rows are one pixel each, so
   `masonry` places each card by its height right under the one above it; the gap between them is in those rows. */
  .grid {
    container: home-grid / inline-size;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(320px, 100%), 1fr));
    grid-auto-rows: 1px;
    column-gap: 16px;
    align-items: start;
  }
  footer {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px 12px;
  }
  .icon {
    display: inline-flex;
  }
  .spinning {
    animation: spin 0.9s linear infinite;
  }
</style>
