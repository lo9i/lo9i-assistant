<script lang="ts">
  import Clock from "@lucide/svelte/icons/clock";
  import { ended, type Card } from "$lib/chat/backgroundWork";
  import { checkTime } from "$lib/chat/followUps";
  import { worked } from "$lib/chat/subagents";
  import { t } from "$lib/i18n.svelte";
  import StatusMark from "../subagents/StatusMark.svelte";

  // A plugin's work (a download) or an automatic check, in its tab beside the chat: what it is, who does it, when, and
  // once it ended all it said came of it (where a file was saved) or what went wrong. Neither reports its steps, and a
  // check's answer is a reply in the conversation.
  let { card }: { card: Card } = $props();
</script>

<section class="work" aria-label={card.title}>
  <header>
    {#if card.status === "scheduled"}
      <Clock size={13} aria-hidden="true" />
      <span class="status">{t("backgroundWork.at", { time: checkTime(card.startedAt) })}</span>
    {:else}
      <StatusMark status={card.status} />
      <span class="status">{t(`subagents.status.${card.status}`)}</span>
      <span class="text-caption">{worked(card.startedAt, card.endedAt)}</span>
    {/if}
  </header>
  <p class="whole">{card.whole}</p>
  <p class="text-caption">{t(`backgroundWork.kind.${card.kind}`)}{card.by ? ` · ${card.by}` : ""}</p>
  {#if card.status === "failed"}
    <h3 class="micro-label">{t("subagents.failedTitle")}</h3>
    <p class="result error-text">{card.result || t("backgroundWork.noReason")}</p>
  {:else if card.result}
    <h3 class="micro-label">{t("backgroundWork.result")}</h3>
    <p class="result">{card.result}</p>
  {:else if card.kind === "follow_up" && card.status !== "stopped"}
    <p class="text-caption">{t(ended(card) ? "backgroundWork.answered" : "backgroundWork.willAnswer")}</p>
  {:else if !ended(card)}
    <p class="text-caption">{t("backgroundWork.noSteps")}</p>
  {/if}
</section>

<style>
  .work {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
  }
  header {
    display: flex;
    align-items: center;
    gap: 8px;
    padding-bottom: 8px;
    border-bottom: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
  }
  .status {
    flex: 1;
    font-weight: 600;
  }
  .whole,
  .result {
    margin: 12px 0 6px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-size: var(--font-size-sm);
  }
  .result {
    margin-top: 0;
  }
  h3 {
    margin: 16px 0 6px;
  }
</style>
