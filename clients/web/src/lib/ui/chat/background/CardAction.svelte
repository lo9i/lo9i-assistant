<script lang="ts">
  import { working, type Card } from "$lib/chat/backgroundWork";
  import { useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import Confirm from "$lib/ui/Confirm.svelte";

  // On a card: Stop while it works, asked first, else Remove (`onremoved` then closes its tab). Only for what lo9i can
  // stop: its own subagents and the coding sessions, not a plugin's work, a check or a coding agent's own subagent.
  type Props = { threadId: string; card: Card; onremoved: (card: Card) => void };
  let { threadId, card, onremoved }: Props = $props();
  const { client, notices } = useDaemon();
  const coding = $derived(card.kind === "coding_task");
  const offered = $derived(coding || (card.kind === "subagent" && !card.within));
  let stopping = $state(false);

  async function act(action: () => Promise<unknown>): Promise<void> {
    try {
      await action();
    } catch (e) {
      notices.report(e);
    }
  }

  function stop(yes: boolean): void {
    stopping = false;
    if (yes) void act(() => (coding ? client.tasks.stop(threadId, card.id) : client.subagents.stop(card.id)));
  }

  async function remove(): Promise<void> {
    const removed = card;
    await (coding ? client.tasks.remove(threadId, removed.id) : client.subagents.remove(removed.id));
    onremoved(removed);
  }
</script>

{#if offered}
  {#if working(card)}
    <button type="button" class="btn btn--ghost btn--sm" onclick={() => (stopping = true)}>{t("subagents.stop")}</button>
  {:else}
    <button type="button" class="btn btn--ghost btn--sm" title={coding ? t("tasks.closeHint") : undefined} onclick={() => act(remove)}
      >{t("subagents.remove")}</button
    >
  {/if}
{/if}

{#if stopping}
  <Confirm
    title={coding ? t("tasks.stopTitle", { agent: card.by }) : t("subagents.stopTitle")}
    text={t(coding ? "tasks.stopText" : "subagents.stopText")}
    action={t("subagents.stop")}
    onanswer={stop}
  />
{/if}

<style>
  /* Small, and over the card's own button, which covers the card (BackgroundCards). */
  button {
    position: relative;
    z-index: 1;
    flex: none;
    margin: -2px -4px -2px 0;
    padding: 1px 8px;
    font-size: var(--font-size-xs);
  }
</style>
