<script lang="ts">
  import MessageSquare from "@lucide/svelte/icons/message-square";
  import Play from "@lucide/svelte/icons/play";
  import Trash2 from "@lucide/svelte/icons/trash-2";
  import { resolve } from "$app/paths";
  import type { ConnectedClient, Conversation, Device } from "$lib/api/types";
  import { fromHistory } from "$lib/chat/transcript";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { formatDate, t } from "$lib/i18n.svelte";
  import { clientLabel, deviceLabel } from "$lib/sessions";
  import Card from "../Card.svelte";
  import Confirm from "../Confirm.svelte";
  import EmptyState from "../EmptyState.svelte";
  import AnonymousPill from "./AnonymousPill.svelte";
  import Thread from "./Thread.svelte";

  type Props = {
    conversation: Conversation | null;
    // Open in this tab.
    open: boolean;
    /** Connected clients on this conversation. */
    sessions: ConnectedClient[];
    devices: Device[] | undefined;
    oncontinue: (threadId: string) => void;
    ondelete: (threadId: string) => void;
  };
  let { conversation, open, sessions, devices, oncontinue, ondelete }: Props = $props();
  let confirming = $state(false);
  const { client } = useDaemon();

  // Reloads when the conversation gets new messages, which updates the conversation list.
  const messages = resource(
    (c) => (conversation ? c.conversations.messages(conversation.thread_id) : Promise.resolve([])),
    ["conversations"],
  );
  const items = $derived(fromHistory(messages.data ?? []).items);
  const counts = $derived({
    messages: items.filter((i) => i.kind === "user" || i.kind === "assistant" || i.kind === "brief").length,
    tools: items.filter((i) => i.kind === "tool").length,
  });

  function when(iso: string): string {
    return formatDate(iso, { dateStyle: "medium", timeStyle: "short" });
  }
</script>

<!-- Two cards of the page's grid, right in it. -->
{#if conversation}
  <Card id="conversation" title={conversation.title || t("common.untitled")}>
    {#snippet status()}
      <AnonymousPill threadId={conversation.thread_id} />
      {#if open}<span class="pill pill--accent">{t("conversations.open")}</span>{/if}
    {/snippet}
    <dl class="facts">
      <dt class="micro-label">{t("conversations.id")}</dt>
      <dd class="id">{conversation.thread_id}</dd>
      <dt class="micro-label">{t("conversations.started")}</dt>
      <dd>{when(conversation.started_at)}</dd>
      <dt class="micro-label">{t("conversations.lastMessage")}</dt>
      <dd>{when(conversation.updated_at)}</dd>
      <dt class="micro-label">{t("conversations.messages")}</dt>
      <dd>{messages.data ? counts.messages : "…"}</dd>
      <dt class="micro-label">{t("conversations.toolCalls")}</dt>
      <dd>{messages.data ? counts.tools : "…"}</dd>
      <dt class="micro-label">{t("conversations.openIn")}</dt>
      <dd>
        {#each sessions as s (`${s.id}-${s.connected_at}`)}
          <span class="session">
            {clientLabel(s)} ·
            {#if s.device_id}
              <a href="{resolve('/settings')}?tab=devices&d={s.device_id}">{deviceLabel(s, devices)}</a>
            {:else}
              {deviceLabel(s, devices)}
            {/if}
          </span>
        {:else}
          <span class="text-caption">{t("conversations.noSession")}</span>
        {/each}
      </dd>
    </dl>
    <div class="actions">
      <button class="btn btn--primary btn--sm" onclick={() => oncontinue(conversation.thread_id)}>
        <Play size={14} />{t("conversations.continue")}
      </button>
      <span class="spacer"></span>
      <button
        class="btn btn--danger btn--sm"
        aria-label={t("conversations.delete")}
        title={t("conversations.delete")}
        onclick={() => (confirming = true)}
      >
        <Trash2 size={14} />
      </button>
    </div>
  </Card>
  {#if confirming}
    <Confirm
      title={t("conversations.deleteTitle")}
      text={t(conversation.anonymous ? "anonymous.deleteText" : "conversations.deleteText")}
      action={t("common.delete")}
      onanswer={(yes) => {
        confirming = false;
        if (yes) ondelete(conversation.thread_id);
      }}
    />
  {/if}
  <Card id="messages" title={t("conversations.messages")} flush>
    <div class="messages">
      {#if messages.error}
        <p class="error-text">{messages.error}</p>
      {:else}
        <!-- A new Thread per conversation, so each one opens at its first message. -->
        {#key conversation.thread_id}
          {@const threadId = conversation.thread_id}
          <Thread
            {items}
            thinking={false}
            name=""
            onsuggest={() => {}}
            loadCall={(callId) => client.conversations.toolCall(threadId, callId)}
            loadStep={(callId, index) => client.conversations.toolCallStep(threadId, callId, index)}
            follow={false}
          >
            {#snippet end()}
              <button class="btn btn--primary reply" onclick={() => oncontinue(conversation.thread_id)}>
                <Play size={14} />{t("conversations.continue")}
              </button>
            {/snippet}
          </Thread>
        {/key}
      {/if}
    </div>
  </Card>
{:else}
  <Card id="conversation" title={t("conversations.title")}>
    <EmptyState icon={MessageSquare} title={t("conversations.noneSelected")} text={t("conversations.pickOne")} />
  </Card>
{/if}

<style>
  .id {
    font-family: var(--font-mono);
    overflow-wrap: anywhere;
    user-select: all;
  }
  .session {
    display: block;
  }
  /* One row however narrow the card: Continue first, Delete (icon only) at the end. */
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .spacer {
    flex: 1;
  }
  /* Where the user's next message would be. */
  .reply {
    align-self: flex-end;
    margin-bottom: 8px;
    border-radius: 16px;
    border-bottom-right-radius: 8px;
  }
  /* They scroll inside, as in the conversation. */
  .messages {
    display: flex;
    flex-direction: column;
    height: calc(100dvh - var(--top-bar-height) - 160px);
    min-height: 320px;
  }
  .error-text {
    padding: 16px;
  }
</style>
