<script lang="ts">
  import { untitled } from "$lib/chat/anonymous";
  import MessagesSquare from "@lucide/svelte/icons/messages-square";
  import { onMount, untrack } from "svelte";
  import type { Conversation } from "$lib/api/types";
  import { cardName, toggledMax, type Layout } from "$lib/chat/cardLayout";
  import { cardStatus } from "$lib/chat/cards";
  import { conversationLayout } from "$lib/conversationLayout.svelte";
  import { external, resource, useDaemon } from "$lib/daemon.svelte";
  import { restoresOnEscape } from "$lib/fullScreen";
  import { t } from "$lib/i18n.svelte";
  import type { PagedList } from "$lib/pagedList.svelte";
  import { useSettingsCards } from "$lib/settingsCards.svelte";
  import CardGrid from "../../CardGrid.svelte";
  import EmptyState from "../../EmptyState.svelte";
  import ListEnd from "../../ListEnd.svelte";
  import SearchField from "../../SearchField.svelte";
  import { openBeside, openConversation } from "../../openConversation";
  import PendingAsk from "../PendingAsk.svelte";
  import ConversationCard from "./ConversationCard.svelte";
  import ConversationPane from "./ConversationPane.svelte";

  // The cards view of Chat's list: each conversation, loaded as they're scrolled, as one of lo9i's cards with its last
  // messages, status and a small message box, the newest activity first until the user lays them out; any one expanded to
  // their whole room. Open beside on a card takes it to the conversation page, next to the conversation shown there
  // (Columns.svelte). The one expanded is a conversation open in this tab (OpenChats), so it's live.
  type Props = {
    /** Those the search matches, newest activity first. */
    conversations: PagedList<Conversation>;
    query: string;
  };
  let { conversations, query = $bindable() }: Props = $props();

  /** What their layout is kept under. */
  const TAB = "conversation-cards";

  const { chats, notices } = useDaemon();
  const open = external(chats.subscribe, chats.getSnapshot);
  const runs = resource((c) => c.runs.inProgress(), ["run", "run_finished"]);
  const tasks = resource((c) => c.tasks.running(), ["agent_task_progress", "agent_task_reports", "background_ended"]);
  const name = resource((c) => c.identity.name(), ["settings"]);

  const layout = $derived(conversationLayout.current);
  const working = $derived(new Set([...(runs.data ?? []), ...(tasks.data ?? [])].map((r) => r.thread_id)));
  const live = $derived(new Map(open.current.chats.map((c) => [c.state.threadId, c.state])));
  const byId = $derived(new Map(conversations.items.map((c) => [c.thread_id, c])));
  const searching = $derived(query.trim() !== "");
  const layouts = useSettingsCards();
  let grid = $state<CardGrid>();
  // The card expanded, in the cards' room.
  const overlay = $derived.by(() => {
    void open.current;
    return layout.maximized === null ? null : chats.find(layout.maximized);
  });

  function change(next: Layout): void {
    conversationLayout.change(next);
  }

  function titleOf(id: string): string {
    return byId.get(id)?.title || untitled(id);
  }

  // Full screen is gone once the page is left.
  onMount(() => () => conversationLayout.restore());

  async function maximize(id: string): Promise<void> {
    try {
      if (layout.maximized !== id && !(await chats.opened(id))) return notices.notify(t("controller.deleted"), "warning");
      change(toggledMax(conversationLayout.current, id));
    } catch (e) {
      notices.report(e);
    }
  }

  /** /clear or /anon in the conversation expanded: a new conversation, or an anonymous one, in its place. */
  async function clearIn(id: string, anonymous: boolean): Promise<void> {
    try {
      const next = (await chats.startNew(anonymous)).getSnapshot().threadId;
      if (conversationLayout.current.maximized === id) change({ ...conversationLayout.current, maximized: next });
    } catch (e) {
      notices.report(e);
    }
  }

  function keydown(e: KeyboardEvent): void {
    if (conversationLayout.current.maximized !== null && restoresOnEscape(e, document)) conversationLayout.restore();
  }

  // The order this browser kept before the daemon did is handed to it, once, unless the user laid them out since.
  $effect(() => {
    const kept = layouts.layout(TAB);
    const order = layout.order;
    if (kept === undefined || order === null) return;
    untrack(() => {
      if (kept === null)
        void layouts.keep(
          TAB,
          order.slice(0, 100).map((id) => ({ id: cardName(id), columns: 0, collapsed: false })),
        );
      change({ ...conversationLayout.current, order: null });
    });
  });
</script>

<svelte:window onkeydown={keydown} />

<!-- A card expanded takes the cards' room; they stay as they were, behind it. -->
<section class:hidden={overlay !== null && layout.maximized !== null}>
  <header class="toolbar">
    <div>
      <h2 class="text-heading">{t("conversations.title")}</h2>
      <p class="text-meta hide-narrow">{t("board.hint")}</p>
    </div>
    <div class="toolbar-actions">
      <SearchField bind:value={query} label={t("conversations.search")} />
      {#if layouts.layout(TAB)}
        <button class="btn btn--ghost btn--sm" title={t("board.newestFirstHint")} onclick={() => grid?.reset()}
          >{t("board.newestFirst")}</button
        >
      {/if}
    </div>
  </header>
  {#if conversations.error && !conversations.items.length}
    <p class="error-text pad">{conversations.error}</p>
  {:else if conversations.loaded && !conversations.items.length && !searching}
    <EmptyState icon={MessagesSquare} title={t("conversations.noneYet")} text={t("conversations.noneYetHint")} />
  {:else}
    {#if conversations.loaded && !conversations.items.length}<p class="text-meta">{t("common.noMatches")}</p>{/if}
    <CardGrid tab={TAB} label={t("nav.chat")} bind:this={grid}>
      {#each conversations.items as conversation (conversation.thread_id)}
        {@const id = conversation.thread_id}
        <ConversationCard
          threadId={id}
          title={titleOf(id)}
          archived={conversation.archived ?? false}
          updatedAt={conversation.updated_at}
          live={live.get(id) ?? null}
          working={working.has(id)}
          name={name.data || t("chat.theAssistant")}
          onopen={() => openConversation(chats, notices, id)}
          onbeside={() => openBeside(chats, notices, conversationLayout, id)}
          onmaximize={() => maximize(id)}
        />
      {/each}
    </CardGrid>
    {#if conversations.loaded}<ListEnd list={conversations} />{/if}
  {/if}
</section>

{#if overlay && layout.maximized}
  {@const id = layout.maximized}
  <div class="expanded">
    <ConversationPane
      chat={overlay}
      title={titleOf(id)}
      status={cardStatus(live.get(id) ?? null, working.has(id), false)}
      maximized
      findable
      onmaximize={() => maximize(id)}
      onopen={() => openConversation(chats, notices, id)}
      onclear={(anonymous) => clearIn(id, anonymous)}
    />
  </div>
{/if}

{#if open.current.moving}
  <PendingAsk approval={open.current.moving} onanswer={(d) => chats.answerMove(d)} floating />
{/if}

<style>
  .hidden {
    display: none;
  }
  .expanded {
    display: flex;
    flex-direction: column;
    height: calc(100dvh - var(--top-bar-height) - 16px);
  }
  .expanded > :global(*) {
    flex: 1;
    min-height: 0;
  }
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px 16px;
    padding: 0 6px 12px;
  }
  .toolbar p {
    margin: 2px 0 0;
  }
  .toolbar-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 6px;
  }
</style>
