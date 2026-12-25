<script lang="ts">
  import type { TaskSession } from "$lib/api/types";
  import type { Card } from "$lib/chat/backgroundWork";
  import { t } from "$lib/i18n.svelte";
  import WorkDetail from "./background/WorkDetail.svelte";
  import SubagentView from "./subagents/SubagentView.svelte";
  import SessionDetail from "./tasks/SessionDetail.svelte";

  // What a background item's tab shows in the chat's place: a subagent's steps and answer, a coding session's work and
  // the box to write to its agent, or what a plugin's work or an automatic check came to.
  type Props = { threadId: string; card: Card; /** Null until they load. */ sessions: TaskSession[] | null; onclose: () => void };
  let { threadId, card, sessions, onclose }: Props = $props();
  const session = $derived(card.kind === "coding_task" ? sessions?.find((s) => s.id === card.id) : undefined);
</script>

<div class="detail" role="tabpanel" aria-label={card.title}>
  {#key card.key}
    {#if card.kind === "subagent"}
      <SubagentView id={card.id} onremoved={onclose} />
    {:else if card.kind !== "coding_task"}
      <WorkDetail {card} />
    {:else if session}
      <SessionDetail {threadId} {session} onremoved={onclose} />
    {:else}
      <p class="text-caption">{t(sessions ? "tasks.gone" : "common.loading")}</p>
    {/if}
  {/key}
</div>

<style>
  /* Over the chat, which stays as it was underneath (ChatPanel). */
  .detail {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    padding: 12px 16px;
  }
</style>
