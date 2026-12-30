<script lang="ts">
  import { onMount } from "svelte";
  import CircleAlert from "@lucide/svelte/icons/circle-alert";
  import House from "@lucide/svelte/icons/house";
  import Plus from "@lucide/svelte/icons/plus";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import RotateCcw from "@lucide/svelte/icons/rotate-ccw";
  import { DaemonUnavailableError } from "$lib/api/errors";
  import type { HomeCard, HomePage, HomeSection } from "$lib/api/types";
  import type { CardLayout } from "$lib/card";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { CONVERSATIONS, dayOf, laidOut, layoutOf, updatedLabel, whileVisible, withCoded, withSection, withoutSection } from "$lib/home";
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
  // As last asked for, so a card just changed doesn't spring back while its save is on its way.
  const layout = $derived.by(() => {
    const latest = saves.latest(sections);
    return home.data?.laid_out || latest !== sections ? layoutOf(latest) : null;
  });

  // The clock the labels read, moved on every minute so "Updated" and the days stay right.
  let now = $state(new Date());
  const today = $derived(dayOf(now));

  // The section being edited: null for a new one; undefined when the editor is closed.
  let editing = $state<HomeSection | null | undefined>(undefined);
  let editError = $state("");
  let removing = $state<HomeSection | null>(null);
  let resetting = $state(false);
  let resettingLayout = $state(false);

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

  async function resetLayout(): Promise<void> {
    try {
      show(await client.home.resetLayout());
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
</script>

{#snippet sectionCard(card: HomeCard)}
  {@const id = card.section.id}
  <SectionCard
    {card}
    icon={installedIcon(servers.data, card.section.plugins[0] ?? "")}
    {today}
    {refreshing}
    onedit={() => edit(card.section)}
    ondelete={() => (removing = card.section)}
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
    <!-- lo9i's cards (docs/page-cards.md): moved, resized and collapsed there, and saved here with their sections. -->
    <lo9i-cards
      {layout}
      onlayoutchange={(e: CustomEvent<CardLayout[]>) => change((latest) => laidOut(latest, e.detail))}
      onlayoutreset={() => (resettingLayout = true)}
    >
      {#each home.data.cards as card (card.section.id)}
        {@render sectionCard(card)}
      {/each}
    </lo9i-cards>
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

{#if resettingLayout}
  <Confirm
    title={t("cards.resetTitle")}
    text={t("cards.resetText", { page: t("nav.home") })}
    action={t("prompt.resetAction")}
    onanswer={(yes) => {
      resettingLayout = false;
      if (yes) void resetLayout();
    }}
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
