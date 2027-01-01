<script lang="ts">
  let tip = $state<{ title: string; status: string; color: string; x: number; y: number } | null>(null);
  function showTip(e: Event, title: string, status: string, color: string) {
    // Past the whole row, not just its title: there it would cover the row's own buttons (Open beside, close).
    const target = e.currentTarget as HTMLElement;
    const r = (target.closest("li") ?? target).getBoundingClientRect();
    tip = { title, status, color, x: r.right + 10, y: r.top + r.height / 2 };
  }
  import { MediaQuery } from "svelte/reactivity";
  import { goto } from "$app/navigation";
  import { page } from "$app/state";
  import { resolve } from "$app/paths";
  import Bell from "@lucide/svelte/icons/bell";
  import Bot from "@lucide/svelte/icons/bot";
  import TextButton from "./quick/TextButton.svelte";
  import VoiceButton from "./quick/VoiceButton.svelte";
  import CalendarClock from "@lucide/svelte/icons/calendar-clock";
  import ChevronDown from "@lucide/svelte/icons/chevron-down";
  import Columns2 from "@lucide/svelte/icons/columns-2";
  import Files from "@lucide/svelte/icons/files";
  import HatGlasses from "@lucide/svelte/icons/hat-glasses";
  import House from "@lucide/svelte/icons/house";
  import MessageCircleQuestion from "@lucide/svelte/icons/message-circle-question-mark";
  import MessageSquare from "@lucide/svelte/icons/message-square";
  import ListChecks from "@lucide/svelte/icons/list-checks";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import MessageCircle from "@lucide/svelte/icons/message-circle";
  import Plus from "@lucide/svelte/icons/plus";
  import Settings from "@lucide/svelte/icons/settings";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import Sparkles from "@lucide/svelte/icons/sparkles";
  import WifiOff from "@lucide/svelte/icons/wifi-off";
  import { putAway } from "$lib/putAway.svelte";
  import X from "@lucide/svelte/icons/x";
  import { useUpdates } from "$lib/availableUpdates.svelte";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t, type Key } from "$lib/i18n.svelte";
  import { pluginLabel } from "$lib/plugins";
  import CollapseButton from "./CollapseButton.svelte";
  import PageItems from "./PageItems.svelte";
  import PluginIcon from "./PluginIcon.svelte";
  import AppUpdate from "./plugins/AppUpdate.svelte";
  import { isAnonymous } from "$lib/chat/anonymous";
  import { columnsOf } from "$lib/chat/cardLayout";
  import { working as taskWorking } from "$lib/chat/codingTasks";
  import { counts } from "$lib/chat/subagents";
  import { conversationLayout } from "$lib/conversationLayout.svelte";
  import type { OpenItem } from "$lib/chat/openList";
  import { CONVERSATION_DRAG, openBeside, startNewHere } from "./openConversation";
  import { OPEN_PAGE, openNow } from "./openNow.svelte";
  import { itemTints } from "$lib/chat/tints";
  import { itemShown, shownItems } from "$lib/pageItems.svelte";
  import { pageHref } from "$lib/pages";
  import { itemsList, sidebar } from "$lib/sidebar.svelte";
  import { tooltip } from "$lib/tooltip";
  import { appAbout } from "./navAbout";
  import { appOrder } from "$lib/appOrder.svelte";

  let { name }: { name: string } = $props();

  const { chats, notices } = useDaemon();
  // Only the icons show, collapsed or on a phone (as the styles below), so an item's tooltip says its name too.
  const phone = new MediaQuery("max-width: 680px", false);
  const iconsOnly = $derived((sidebar.collapsed && !sidebar.peek) || phone.current);
  // Collapsed, hovering the sidebar for a moment shows it whole over the page, until the pointer leaves it.
  let peekTimer: ReturnType<typeof setTimeout> | undefined;
  function peekIn(): void {
    if (!sidebar.collapsed || phone.current) return;
    clearTimeout(peekTimer);
    peekTimer = setTimeout(() => (sidebar.peek = true), 300);
  }
  function peekOut(): void {
    clearTimeout(peekTimer);
    sidebar.peek = false;
  }
  // MCP servers that come with a web page, shown in an iframe (routes/pages/[name]).
  const servers = resource((c) => c.mcp.servers(), ["mcp"]);
  const pages = $derived(appOrder.sort((servers.data ?? []).filter((s) => s.page && s.enabled)));
  // What the apps' plugins count beside them (core/mcp/badges.py: the bills due today), asked for when the apps that
  // count change, when a `badges` event says a count may have, and when the user's day ends. Not on `mcp` events:
  // counting starts the plugin, which is one.
  const counting = $derived(
    pages
      .filter((p) => p.badge)
      .map((p) => p.name)
      .join(),
  );
  const badges = resource((c) => (counting ? c.mcp.badges() : Promise.resolve(null)), ["badges"]);
  const badgeOf = $derived(new Map((badges.data?.badges ?? []).map((b) => [b.name, b])));
  $effect(() => {
    const seconds = badges.data?.next_day_in;
    if (!seconds) return;
    const timer = setTimeout(() => badges.reload(), seconds * 1000);
    return () => clearTimeout(timer);
  });
  // The app being dragged to a new place among the apps, and the one it's over.
  let draggingApp = $state<string | null>(null);
  let overApp = $state<string | null>(null);
  function dropApp(target: string): void {
    if (draggingApp)
      appOrder.move(
        pages.map((p) => p.name),
        draggingApp,
        target,
      );
    draggingApp = overApp = null;
  }
  // Failures are stored with the servers and skills, the health check's with its reports, and the briefing's and
  // reviews' with them, so their events refresh the count.
  const alerts = resource((c) => c.alerts.list(), ["mcp", "skills", "doctor", "proactive"]);
  const updates = useUpdates();
  // The apps whose plugin has one, by name: their icon offers it.
  const appUpdates = $derived(new Map((updates.data ?? []).filter((u) => u.kind === "server").map((u) => [u.name, u])));
  // What needs the user (the reminders they asked for), counted until the Notifications page is seen.
  const notifications = resource((c) => c.notifications.list(), ["notifications"]);
  const unread = $derived((notifications.data ?? []).filter((n) => !n.read).length);
  // Every conversation's background subagents and coding sessions, counted while they work: the Subagents page lists
  // both. A session's start and end change its conversation's record, a `tasks_beside` event.
  const subagents = resource((c) => c.subagents.list(), ["subagents"]);
  const taskSessions = resource((c) => c.tasks.everywhere(), ["tasks_beside"]);
  const subagentsWorking = $derived(counts(subagents.data ?? []).working + (taskSessions.data ?? []).filter(taskWorking).length);

  // Chat is the list of conversations. Under it: the ones open in this tab, side by side, and any other with
  // a reply or a coding task running or waiting for the user's answer, whoever started it. Open one to show it; the others keep going. Open beside, or
  // dragging one onto the conversation page, shows it next to the conversation shown there.
  const CHAT = resolve("/conversations");
  const OPEN = OPEN_PAGE;
  const open = openNow();
  const everything = $derived(open.items);
  // The conversations the conversation page shows together with the one shown there: they have no Open beside, and
  // their icon says they're together.
  const together = $derived.by(() => {
    const shown = everything.find((entry) => entry.active)?.threadId;
    return shown === undefined ? [] : columnsOf(conversationLayout.current, shown);
  });

  // On the conversation page with several shown, the new one joins them.
  async function startNew(anonymous = false): Promise<void> {
    if (page.url.pathname === OPEN) await startNewHere(chats, conversationLayout, anonymous);
    else await chats.startNew(anonymous);
    await goto(OPEN);
  }

  /** What its tip says under its title. */
  function statusOf(entry: OpenItem): string {
    const doing = entry.waiting ? t("nav.waiting") : entry.running ? t("nav.working") : "";
    return [isAnonymous(entry.threadId) ? t("anonymous.badge") : "", doing].filter(Boolean).join(" · ");
  }

  function dragConversation(e: DragEvent, threadId: string): void {
    if (!e.dataTransfer) return;
    e.dataTransfer.setData(CONVERSATION_DRAG, threadId);
    e.dataTransfer.effectAllowed = "copy";
  }

  type Add = { label: Key; about: Key; Icon: typeof Plus; run: () => Promise<void> };

  type Item = {
    href: string;
    label: Key;
    // What the page is for, in its tooltip.
    about: Key;
    Icon: typeof Plus;
    adds?: Add[];
    count?: () => number;
    // What the count counts, for screen readers; "new" when not given.
    counted?: Key;
    // A count that is no warning (plugin updates, subagents working): the theme teal; red is kept for warnings.
    news?: boolean;
    also?: string[];
    // Active only on this exact path, for a page with pages under it that have their own item.
    exact?: boolean;
  };
  const ALERTS = resolve("/alerts");
  const HOME = resolve("/home");
  const NOTIFICATIONS = resolve("/notifications");
  const NAV: Item[] = [
    // The open conversations show under Chat. Its count is those waiting for an answer, for when that list is hidden
    // (the sidebar collapsed, a phone).
    {
      href: CHAT,
      label: "nav.chat",
      about: "nav.about.chat",
      Icon: MessageCircle,
      adds: [
        { label: "anonymous.new", about: "nav.about.newAnonymous", Icon: HatGlasses, run: () => startNew(true) },
        { label: "nav.newConversation", about: "nav.about.newConversation", Icon: Plus, run: () => startNew() },
      ],
      exact: true,
      count: () => open.waiting,
      counted: "nav.waitingCount",
      news: true,
    },
    {
      href: resolve("/subagents"),
      label: "nav.subagents",
      about: "nav.about.subagents",
      Icon: Bot,
      count: () => subagentsWorking,
      counted: "nav.workingCount",
      news: true,
    },
    { href: resolve("/files"), label: "nav.files", about: "nav.about.files", Icon: Files },
    { href: resolve("/jobs"), label: "nav.jobs", about: "nav.about.jobs", Icon: CalendarClock },
    {
      href: NOTIFICATIONS,
      label: "nav.notifications",
      about: "nav.about.notifications",
      Icon: ListChecks,
      count: () => unread,
      news: true,
    },
    // About you, Skills, Plugins, MCP servers, Logs and Health are settings tabs with pages of their own; plugin updates
    // show here.
    {
      href: resolve("/settings"),
      label: "nav.settings",
      about: "nav.about.settings",
      Icon: Settings,
      also: [resolve("/memory"), resolve("/skills"), resolve("/plugins"), resolve("/mcp"), resolve("/logs"), resolve("/doctor")],
      count: () => updates.data?.length ?? 0,
      news: true,
    },
  ];

  const tint = (id: string): string => open.tint(id);
</script>

<aside class="sidebar" onmouseenter={peekIn} onmouseleave={peekOut}>
  <div class="brand">
    <span class="mark"><Sparkles size={16} /></span>
    <!-- The notice every page shows, put away: a restart coming, a new version, the daemon away. Click: shown again. -->
    {#if putAway.current}
      {@const away = putAway.current}
      {@const said = away.waiting ? `${away.label} (${away.waiting})` : away.label}
      <button
        class="away {away.kind}"
        aria-label={`${said}. ${t("banner.tag.show")}`}
        onclick={() => putAway.reopen()}
        {@attach tooltip(said, "right")}
      >
        {#if away.kind === "lost"}<WifiOff size={10} />{:else}<RefreshCw size={10} />{/if}
      </button>
    {/if}
    <span class="brand-name label">{name}</span>
    <CollapseButton
      edge="left"
      collapsed={sidebar.collapsed}
      label={sidebar.collapsed ? t("nav.expand") : t("nav.collapse")}
      title={t("nav.toggle")}
      tip="right"
      onclick={() => sidebar.toggle()}
    />
  </div>
  <nav aria-label={t("nav.pages")}>
    {#each NAV as item (item.href)}
      {@const active = item.exact
        ? page.url.pathname === item.href
        : [item.href, ...(item.also ?? [])].some((href) => page.url.pathname.startsWith(href))}
      {@const count = item.count?.() ?? 0}
      {@const counted = count ? t(item.counted ?? "nav.newCount", { count }) : ""}
      <div class="nav-row">
        <a
          href={item.href}
          class="nav-item"
          aria-current={active ? "page" : undefined}
          aria-label={iconsOnly ? [t(item.label), counted].filter(Boolean).join(", ") : undefined}
          {@attach tooltip({ name: iconsOnly ? t(item.label) : undefined, about: t(item.about) }, "right")}
        >
          <item.Icon size={20} />
          <span class="label">{t(item.label)}</span>
          {#if count}<span class="count" class:news={item.news} aria-label={counted}>{count}</span>{/if}
        </a>
        {#if item.adds}
          <div class="adds">
            {#each item.adds as add (add.label)}
              <button
                class="add"
                aria-label={t(add.label)}
                onclick={() => add.run()}
                {@attach tooltip({ name: t(add.label), about: t(add.about) }, "right")}
              >
                <add.Icon size={16} />
              </button>
            {/each}
          </div>
        {/if}
      </div>
      {#if item.href === CHAT && everything.length}
        <ul class="open" aria-label={t("nav.openConversations")}>
          {#each everything as entry (entry.key ?? entry.threadId)}
            <li class="branch">
              <button
                class="branch-item"
                draggable="true"
                ondragstart={(e) => dragConversation(e, entry.threadId)}
                style:--tint={tint(entry.threadId)}
                class:current={entry.active && page.url.pathname === OPEN}
                aria-current={entry.active && page.url.pathname === OPEN ? "true" : undefined}
                onmouseenter={(e) => showTip(e, entry.title, statusOf(entry), tint(entry.threadId))}
                onmouseleave={() => (tip = null)}
                onfocus={(e) => showTip(e, entry.title, "", tint(entry.threadId))}
                onblur={() => (tip = null)}
                onclick={() => open.show(entry)}
              >
                {#if entry.waiting}<MessageCircleQuestion size={14} class="asks" aria-hidden="true" />
                {:else if entry.running}<LoaderCircle size={14} class="spin" aria-label={t("nav.working")} />
                {:else if together.length > 1 && together.includes(entry.threadId)}<Columns2
                    size={14}
                    aria-label={t("nav.shownTogether")}
                  />
                {:else if isAnonymous(entry.threadId)}<HatGlasses size={14} aria-label={t("anonymous.badge")} />
                {:else}<MessageSquare size={14} />{/if}
                <span>{entry.title}</span>
                {#if entry.waiting}<i class="waiting" aria-label={t("nav.waiting")}></i>{/if}
              </button>
              {#if !together.includes(entry.threadId)}
                <button
                  class="close beside"
                  aria-label={t("nav.openBeside", { title: entry.title })}
                  onclick={() => openBeside(chats, notices, conversationLayout, entry.threadId)}
                  {@attach tooltip(t("nav.openBesideHint"), "right")}><Columns2 size={14} /></button
                >
              {/if}
              {#if entry.key !== null}
                {@const key = entry.key}
                <button
                  class="close"
                  aria-label={t("nav.closeConversation", { title: entry.title })}
                  onclick={() => open.close(key)}
                  {@attach tooltip(
                    {
                      name: t("common.close"),
                      about: t(isAnonymous(entry.threadId) ? "nav.about.closeAnonymous" : "nav.about.close"),
                    },
                    "right",
                  )}><X size={14} /></button
                >
              {/if}
            </li>
          {/each}
        </ul>
      {/if}
    {/each}
    {#if pages.length}<hr class="divider" />{/if}
    {#each pages as p (p.name)}
      <PageItems plugin={p}>
        {#snippet children(items)}
          {@const href = resolve("/pages/[name]", { name: p.name })}
          {@const update = appUpdates.get(p.name)}
          {@const badge = badgeOf.get(p.name)}
          {@const counted = badge ? badge.label || t("nav.pluginCount", { count: badge.count }) : ""}
          {@const about = appAbout(p.name)}
          {@const list = itemsList(p.name)}
          {@const listed = shownItems(items, p.name)}
          {@const colors = itemTints.for(listed.shown.map((item) => `${p.name}/${item.id}`))}
          <div
            class="nav-row app-row"
            class:drop-target={overApp === p.name && draggingApp !== p.name}
            role="listitem"
            draggable="true"
            ondragstart={(e) => {
              draggingApp = p.name;
              if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
            }}
            ondragover={(e) => {
              if (!draggingApp) return;
              e.preventDefault();
              overApp = p.name;
            }}
            ondragleave={() => overApp === p.name && (overApp = null)}
            ondrop={(e) => {
              e.preventDefault();
              dropApp(p.name);
            }}
            ondragend={() => (draggingApp = overApp = null)}
          >
            <a
              {href}
              class="nav-item"
              draggable="false"
              aria-current={page.url.pathname === href ? "page" : undefined}
              aria-label={iconsOnly ? [pluginLabel(p.name), counted].filter(Boolean).join(", ") : undefined}
              {@attach tooltip(
                {
                  name: iconsOnly ? pluginLabel(p.name) : undefined,
                  about: about && t(about),
                  note: [badge?.label, t("nav.dragToReorder")].filter(Boolean).join(" · "),
                },
                "right",
              )}
            >
              <PluginIcon icon={p.icon} size={20} />
              <span class="label">{pluginLabel(p.name)}</span>
              {#if badge}<span class="badge" aria-label={counted}>{badge.count}</span>{/if}
            </a>
            {#if update}<AppUpdate {update} />{/if}
            {#if items.length && !iconsOnly}
              {@const said = t(list.collapsed ? "nav.showItems" : "nav.hideItems", { name: pluginLabel(p.name) })}
              <div class="adds">
                <button
                  class="add fold"
                  class:folded={list.collapsed}
                  aria-label={said}
                  aria-expanded={!list.collapsed}
                  onclick={() => list.toggle()}
                  {@attach tooltip(said, "right")}
                >
                  <ChevronDown size={16} />
                </button>
              </div>
            {/if}
          </div>
          <!-- What the page holds, the last used first, as the conversations under Chat. -->
          {#if items.length && !list.collapsed}
            <ul class="open" aria-label={pluginLabel(p.name)}>
              {#each listed.shown as item (item.id)}
                {@const tint = colors[`${p.name}/${item.id}`]}
                {@const current = page.url.pathname === href && itemShown.is(p.name, item.id)}
                <li class="branch">
                  <button
                    class="branch-item"
                    class:current
                    style:--tint={tint}
                    aria-current={current ? "true" : undefined}
                    onmouseenter={(e) => showTip(e, item.name, item.about, tint)}
                    onmouseleave={() => (tip = null)}
                    onfocus={(e) => showTip(e, item.name, item.about, tint)}
                    onblur={() => (tip = null)}
                    onclick={() => goto(pageHref(href, item.path))}
                  >
                    <PluginIcon icon={p.icon} size={14} />
                    <span>{item.name}</span>
                  </button>
                </li>
              {/each}
              {#if listed.more}
                <li class="branch"><a class="branch-item more" {href}><span>{t("nav.moreItems", { count: listed.more })}</span></a></li>
              {/if}
            </ul>
          {/if}
        {/snippet}
      </PageItems>
    {/each}
  </nav>
  <!-- At the bottom, on its own: what needs attention. -->
  <div class="footer-slot">
    <!-- Last: alerts, and a short message or voice to the assistant (sent to the inbox, routed on). -->
    <div class="bar">
      <a
        href={HOME}
        class="bar-item"
        aria-current={page.url.pathname === HOME ? "page" : undefined}
        aria-label={t("nav.home")}
        {@attach tooltip({ name: t("nav.home"), about: t("nav.about.home") }, "above")}
      >
        <House size={18} />
      </a>
      <a
        href={ALERTS}
        class="bar-item"
        aria-current={page.url.pathname.startsWith(ALERTS) ? "page" : undefined}
        aria-label={t("nav.alerts")}
        {@attach tooltip({ name: t("nav.alerts"), about: t("nav.about.alerts") }, "above")}
      >
        <Bell size={18} />
        {#if alerts.data?.length}<span class="count" aria-label={t("nav.newCount", { count: alerts.data.length })}
            >{alerts.data.length}</span
          >{/if}
      </a>
      <TextButton />
      <VoiceButton />
    </div>
  </div>
</aside>

{#if tip}
  <div class="tip conv-tip" role="tooltip" style="left: {tip.x}px; top: {tip.y}px">
    <span class="tip-title"><i style="background: {tip.color}"></i>{tip.title}</span>
    {#if tip.status}<span class="tip-status">{tip.status}</span>{/if}
  </div>
{/if}

<style>
  .conv-tip {
    transform: translateY(-50%);
    display: flex;
    flex-direction: column;
    gap: 2px;
    animation: tip-in 0.12s ease;
  }
  @keyframes tip-in {
    from {
      opacity: 0;
      transform: translate(-4px, -50%);
    }
  }
  .tip-title {
    display: flex;
    align-items: baseline;
    gap: 6px;
    color: var(--color-text-primary);
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  .tip-title i {
    flex: none;
    width: 8px;
    height: 8px;
    border-radius: 50%;
  }
  .tip-status {
    color: var(--color-text-muted);
  }
  .sidebar {
    position: sticky;
    /* Above the page, so the quick panels it holds aren't covered by the chat. */
    z-index: var(--z-popover);
    top: 8px;
    height: calc(100vh - 16px);
    margin: 8px 0 8px 8px;
    display: flex;
    flex-direction: column;
    gap: 16px;
    overflow: hidden;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-sidebar);
    background: var(--sidebar-bg);
  }
  .brand {
    position: relative;
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 16px;
    border-bottom: 1px solid var(--color-border);
  }
  .mark {
    display: grid;
    place-items: center;
    flex: none;
    width: 28px;
    height: 28px;
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--color-brand) 18%, transparent);
    color: var(--color-brand);
  }
  /* On the mark's top right corner, ringed in the sidebar's colour so it reads as a badge. */
  .away {
    position: absolute;
    top: 5px;
    left: 34px;
    display: grid;
    place-items: center;
    width: 18px;
    height: 18px;
    padding: 0;
    border: 2px solid var(--surface-raised-bg);
    border-radius: 50%;
    background: var(--color-warn);
    color: #1a1a1a;
    cursor: pointer;
  }
  .away.fresh {
    background: var(--color-accent);
  }
  .away.lost {
    background: var(--color-text-muted);
  }
  .brand-name {
    flex: 1;
    font-size: var(--font-size-md);
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  nav {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 3.2px;
    padding-inline: 8px;
    overflow-y: auto;
  }
  .divider {
    flex: none;
    margin: 4px 4px;
    border: 0;
    border-top: 1px solid var(--color-border);
  }
  .footer-slot {
    padding: 8px;
    border-top: 1px solid var(--color-border);
  }
  .nav-item {
    position: relative;
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 8px 12px;
    border: 0;
    border-radius: var(--radius-md);
    background: none;
    color: var(--color-text-muted);
    font-size: var(--font-size-sm);
    font-weight: 500;
    text-decoration: none;
    white-space: nowrap;
    cursor: pointer;
    transition:
      background 0.12s ease,
      color 0.12s ease;
  }
  .nav-row {
    position: relative;
    display: flex;
  }
  .nav-row .nav-item {
    flex: 1;
    min-width: 0;
  }
  /* On the icon's corner, so it shows with the sidebar collapsed too. */
  .count {
    position: absolute;
    top: 4px;
    left: 24px;
    min-width: 16px;
    height: 16px;
    padding: 0 4px;
    border-radius: var(--radius-full);
    background: var(--color-danger);
    color: #fff;
    font-size: 10px;
    font-weight: 700;
    line-height: 16px;
    text-align: center;
  }
  .count.news {
    background: var(--glow);
    color: #0b0d12;
  }
  /* A plugin's count: quiet, a faint tint of the theme's teal, at the row's end; on the icon's corner collapsed. */
  .badge {
    flex: none;
    min-width: 18px;
    margin-left: auto;
    padding: 0 6px;
    border-radius: var(--radius-full);
    background: color-mix(in srgb, var(--glow) 18%, transparent);
    color: var(--color-text-primary);
    font-size: 11px;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    line-height: 18px;
    text-align: center;
  }
  :global(.collapsed) .badge {
    position: absolute;
    top: 4px;
    left: 26px;
    min-width: 15px;
    padding: 0 3px;
    background: color-mix(in srgb, var(--glow) 30%, var(--surface-raised-bg));
    font-size: 9px;
    line-height: 15px;
  }
  @media (max-width: 680px) {
    .badge {
      position: absolute;
      top: 4px;
      left: 26px;
      min-width: 15px;
      padding: 0 3px;
      background: color-mix(in srgb, var(--glow) 30%, var(--surface-raised-bg));
      font-size: 9px;
      line-height: 15px;
    }
  }
  .adds {
    position: absolute;
    top: 50%;
    right: 6px;
    display: flex;
    transform: translateY(-50%);
  }
  .add {
    display: grid;
    place-items: center;
    width: 28px;
    height: 28px;
    border: 0;
    border-radius: var(--radius-sm);
    background: none;
    color: var(--color-text-muted);
    cursor: pointer;
    transition:
      background 0.12s ease,
      color 0.12s ease;
  }
  .add:hover {
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-primary);
  }
  .app-row {
    cursor: grab;
  }
  /* What folds the list of what the page holds: at the row's right end, the update button before it. */
  .fold :global(svg) {
    transition: transform 0.18s ease;
  }
  .fold.folded :global(svg) {
    transform: rotate(-90deg);
  }
  .app-row:has(.fold) .nav-item {
    padding-right: 38px;
  }
  .app-row:has(.fold) :global(.app-update) {
    right: 36px;
  }
  .app-row:has(.fold):has(:global(.app-update)) .nav-item {
    padding-right: 68px;
  }
  /* Room for the update button at the row's right end. */
  .app-row:has(:global(.app-update)) .nav-item {
    padding-right: 40px;
  }
  :global(.collapsed) .app-row .nav-item {
    padding-right: 0;
  }
  @media (max-width: 680px) {
    .app-row .nav-item {
      padding-right: 0;
    }
  }
  .app-row.drop-target {
    box-shadow: inset 0 2px 0 var(--color-accent);
  }
  .nav-item:hover,
  .nav-item[aria-current="page"] {
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-primary);
  }
  .nav-item[aria-current="page"]::before {
    content: "";
    position: absolute;
    left: 0;
    top: 8px;
    bottom: 8px;
    width: 3px;
    border-radius: 0 2px 2px 0;
    background: var(--color-accent);
  }
  /* The conversations open in this tab, and others working, under Chat. */
  .open {
    margin: 2px 0 4px 22px;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 0;
  }
  .branch {
    display: flex;
    align-items: center;
    gap: 2px;
  }
  .branch-item {
    flex: 1;
    min-width: 0;
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 5px 8px;
    border: 0;
    border-left: 2px solid var(--tint);
    border-radius: 0;
    background: none;
    color: var(--color-text-muted);
    font-size: var(--font-size-xs);
    text-align: left;
    cursor: pointer;
  }
  /* As far in as the titles above it, past their icons. */
  .branch-item.more {
    --tint: transparent;
    padding-left: 28px;
    text-decoration: none;
  }
  .branch-item span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .branch-item :global(svg) {
    flex: none;
    color: var(--color-text-muted);
  }
  .branch-item :global(svg.asks) {
    color: var(--color-accent);
  }
  .waiting {
    flex: none;
    width: 8px;
    height: 8px;
    margin-left: auto;
    border-radius: var(--radius-full);
    background: var(--color-accent);
  }
  .branch-item :global(.spin) {
    animation: spin 1s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .branch-item :global(.spin) {
      animation: none;
    }
  }
  .close {
    display: grid;
    place-items: center;
    flex: none;
    width: 26px;
    height: 26px;
    border: 0;
    border-radius: var(--radius-sm);
    background: none;
    color: var(--color-text-muted);
    cursor: pointer;
  }
  /* Open beside shows on the row the pointer is on, so the titles keep their room; always where nothing hovers. */
  @media (hover: hover) {
    .branch:not(:hover):not(:focus-within) .beside {
      display: none;
    }
  }
  .branch-item:hover,
  .branch-item.current,
  .close:hover {
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-primary);
  }
  :global(.collapsed) .open {
    display: none;
  }
  :global(.collapsed) .label,
  :global(.collapsed) .mark {
    display: none;
  }
  :global(.collapsed) .brand {
    justify-content: center;
    padding: 10px 0;
  }
  /* The mark is hidden: the badge sits on the button that opens the sidebar. */
  :global(.collapsed) .away {
    left: auto;
    right: 6px;
    top: 3px;
  }
  :global(.collapsed) .nav-item {
    justify-content: center;
    padding: 10px 0;
  }
  :global(.collapsed) .adds {
    display: none;
  }
  /* Collapsed, the icon sits centred: counts hang off its top right corner, inside the narrow rail. */
  :global(.collapsed) .nav-item .count,
  :global(.collapsed) .badge {
    top: 2px;
    left: calc(50% + 2px);
    min-width: 14px;
    height: 14px;
    padding: 0 3px;
    font-size: 9px;
    line-height: 14px;
  }
  @media (max-width: 680px) {
    .label,
    .mark,
    .brand :global(.collapse),
    .adds,
    .open {
      display: none;
    }
    .nav-item {
      justify-content: center;
      padding: 10px 0;
    }
  }
  .bar {
    display: flex;
    justify-content: space-around;
    gap: 4px;
    margin-top: 4px;
  }
  .bar :global(.bar-item) {
    position: relative;
    display: grid;
    place-items: center;
    width: 36px;
    height: 36px;
    border: 0;
    border-radius: var(--radius-md);
    background: none;
    color: var(--color-text-muted);
    cursor: pointer;
    transition:
      background 0.12s ease,
      color 0.12s ease;
  }
  .bar :global(.bar-item:hover),
  .bar :global(.bar-item[aria-current="page"]) {
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-primary);
  }
  .bar .count {
    top: 2px;
    left: 20px;
  }
  :global(.collapsed) .bar {
    flex-direction: column;
    align-items: center;
  }
  @media (max-width: 680px) {
    .bar {
      flex-direction: column;
      align-items: center;
    }
  }
  /* Collapsed: a narrow rail with smaller icons. */
  :global(.collapsed) nav {
    padding-inline: 4px;
  }
  :global(.collapsed) .nav-item :global(svg),
  :global(.collapsed) .bar :global(svg) {
    width: 16px;
    height: 16px;
  }
  :global(.collapsed) .bar :global(.bar-item) {
    width: 28px;
    height: 28px;
  }
  /* Collapsed, the alerts count shrinks like the nav counts so it stays inside the narrow rail. */
  :global(.collapsed) .bar .count {
    top: -2px;
    left: calc(50% + 1px);
    min-width: 14px;
    height: 14px;
    padding: 0 3px;
    font-size: 9px;
    line-height: 14px;
  }
</style>
