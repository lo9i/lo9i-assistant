<script lang="ts">
  import { goto } from "$app/navigation";
  import { resolve } from "$app/paths";
  import { page } from "$app/state";
  import LayoutGrid from "@lucide/svelte/icons/layout-grid";
  import List from "@lucide/svelte/icons/list";
  import Plus from "@lucide/svelte/icons/plus";
  import type { View } from "$lib/chat/cardLayout";
  import { conversationLayout } from "$lib/conversationLayout.svelte";
  import { external, pagedResource, resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import ConversationBoard from "$lib/ui/chat/board/ConversationBoard.svelte";
  import ConversationPreview from "$lib/ui/chat/ConversationPreview.svelte";
  import ConversationsTable from "$lib/ui/chat/ConversationsTable.svelte";
  import { openConversation } from "$lib/ui/openConversation";
  import NewAnonymousButton from "$lib/ui/chat/NewAnonymousButton.svelte";
  import OpenSwitcher from "$lib/ui/chat/OpenSwitcher.svelte";
  import TopBar from "$lib/ui/TopBar.svelte";

  // What Chat opens to: the conversations, newest activity first, loaded a page at a time as they're scrolled.
  const PAGE_SIZE = 20;
  const OPEN = resolve("/conversations/open");
  const { chats, client, notices } = useDaemon();
  const open = external(chats.subscribe, chats.getSnapshot);
  const current = $derived(open.current.chats.find((c) => c.key === open.current.activeKey)?.state.threadId ?? null);
  const openThreads = $derived(open.current.chats.map((c) => c.state.threadId));
  let query = $state("");
  // The daemon searches titles and what was said, once typing pauses, so those not loaded yet are found too.
  let searched = $state("");
  $effect(() => {
    const words = query.trim();
    const timer = setTimeout(() => (searched = words), 250);
    return () => clearTimeout(timer);
  });
  // Never the inbox: it routes messages, it isn't a conversation to read. Nor plugin pages': their Ask cards show them.
  const conversations = pagedResource(
    (c, page) => c.conversations.page(searched, page),
    (c) => c.thread_id,
    ["conversations"],
    PAGE_SIZE,
  );
  const clients = resource((c) => c.clients.list(), ["clients"]);
  const devices = resource((c) => c.devices.list(), ["devices"]);
  // Links from other pages (Active sessions, Notifications) pick a conversation with ?c=<thread id>.
  let picked = $state<string | null>(page.url.searchParams.get("c"));

  // The one picked and this tab's, by their ids: the list may not have loaded them, or its search leave them out.
  const wanted = resource(
    (c) => Promise.all([picked, current].map((id) => (id === null ? null : c.conversations.get(id)))),
    ["conversations"],
  );
  const known = (id: string | null) => conversations.items.find((c) => c.thread_id === id) ?? wanted.data?.find((c) => c?.thread_id === id);

  // Until one is picked: this tab's conversation, or the most recent one.
  // A link can pick one the list leaves out (a file sent from a plugin's page).
  const conversation = $derived.by(() => {
    const asked = known(picked);
    if (asked && !asked.inbox) return asked;
    const here = known(current);
    if (here && !here.inbox && !here.page) return here;
    // Not the most recent one while the daemon hasn't said whether those are there.
    if (wanted.data === undefined && wanted.error === null) return null;
    return conversations.items[0] ?? null;
  });
  const selected = $derived(conversation?.thread_id ?? null);
  const sessions = $derived((clients.data ?? []).filter((c) => c.thread_id && c.thread_id === selected));

  async function continueWith(threadId: string): Promise<void> {
    await openConversation(chats, notices, threadId);
  }

  // One open here can't be deleted while it's open: it's closed first.
  async function remove(threadId: string): Promise<void> {
    const list = conversations.items;
    const next = list[list.findIndex((c) => c.thread_id === threadId) + 1] ?? list.find((c) => c.thread_id !== threadId);
    try {
      const opened = open.current.chats.find((c) => c.state.threadId === threadId);
      if (opened) await chats.close(opened.key);
      await client.conversations.delete(threadId);
      picked = next?.thread_id ?? null;
    } catch (e) {
      notices.report(e);
    }
  }

  async function startNew(anonymous = false): Promise<void> {
    await chats.startNew(anonymous);
    await goto(OPEN);
  }

  // As a list with a preview, or as cards some of which open side by side; kept per browser.
  const view = $derived(conversationLayout.current.view);
  function show(next: View): void {
    conversationLayout.change({ ...conversationLayout.current, view: next });
  }
</script>

<TopBar title={t("nav.chat")} flush>
  {#snippet actions()}
    <div class="views" role="group" aria-label={t("conversations.title")}>
      <button
        class="btn btn--ghost btn--sm"
        class:on={view === "list"}
        aria-pressed={view === "list"}
        title={t("board.listHint")}
        onclick={() => show("list")}><List size={16} /><span class="hide-narrow">{t("board.list")}</span></button
      >
      <button
        class="btn btn--ghost btn--sm"
        class:on={view === "cards"}
        aria-pressed={view === "cards"}
        title={t("board.cardsHint")}
        onclick={() => show("cards")}><LayoutGrid size={16} /><span class="hide-narrow">{t("board.cards")}</span></button
      >
    </div>
    <OpenSwitcher />
    <NewAnonymousButton onclick={() => startNew(true)} />
    <button class="btn btn--primary" onclick={() => startNew()}
      ><Plus size={16} /><span class="hide-narrow">{t("nav.newConversation")}</span></button
    >
  {/snippet}
</TopBar>

<div class="screen">
  {#if view === "cards"}
    <ConversationBoard {conversations} bind:query />
  {:else}
    <div class="lists">
      <ConversationsTable
        {conversations}
        bind:query
        {selected}
        open={openThreads}
        onselect={(id) => (picked = id)}
        oncontinue={continueWith}
      />
      <ConversationPreview
        {conversation}
        open={selected !== null && openThreads.includes(selected)}
        {sessions}
        devices={devices.data}
        oncontinue={continueWith}
        ondelete={remove}
      />
    </div>
  {/if}
</div>

<style>
  .views {
    display: flex;
    gap: 2px;
    padding: 2px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
  }
  .views .btn {
    padding: 5px 10px;
  }
  .views .btn.on {
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-primary);
  }
  .screen {
    display: flex;
    flex-direction: column;
    gap: 16px;
    /* As an open conversation: 10px from the sidebar, 8px from the right edge. */
    padding: 0 8px 8px 0;
    height: calc(100dvh - var(--top-bar-height));
    margin-left: 10px;
  }
  .lists {
    flex: 1;
    min-height: 0;
    display: flex;
    /* The table takes the height of its rows, up to the screen; the preview keeps the full height. */
    align-items: flex-start;
    gap: 16px;
  }
  /* The table takes three quarters of the width, the preview the rest. */
  .lists > :global(:first-child) {
    flex: 3 1 0;
    min-width: 0;
    max-height: 100%;
  }
  .lists > :global(:last-child) {
    flex: 1 1 0;
    align-self: stretch;
    min-width: 0;
  }
  @media (max-width: 900px) {
    .lists {
      flex-direction: column;
      align-items: stretch;
    }
  }
  @media (max-width: 680px) {
    .screen {
      padding: 0 8px 8px;
      gap: 8px;
    }
  }
</style>
