<script lang="ts">
  import { ended, type Card } from "$lib/chat/backgroundWork";
  import { checkTime } from "$lib/chat/followUps";
  import { worked } from "$lib/chat/subagents";
  import { t } from "$lib/i18n.svelte";

  // A plugin's work (a download) or an automatic check, in its tab beside the chat: what it is, who does it, when, and
  // once it ended all it said came of it (where a file was saved) or what went wrong. Neither reports its steps, and a
  // check's answer is a reply in the conversation.
  let { card }: { card: Card } = $props();
  const when = $derived(
    card.status === "scheduled" ? t("backgroundWork.at", { time: checkTime(card.startedAt) }) : worked(card.startedAt, card.endedAt),
  );
</script>

<section class="work" aria-label={card.title}>
  <p class="whole">{card.whole}</p>
  <p class="text-caption">{t(`backgroundWork.kind.${card.kind}`)}{card.by ? ` · ${card.by}` : ""} · {when}</p>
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
  .whole,
  .result {
    margin: 0 0 6px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-size: var(--font-size-sm);
  }
  h3 {
    margin: 16px 0 6px;
  }
</style>
