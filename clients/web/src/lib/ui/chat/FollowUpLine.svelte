<script lang="ts">
  import Clock from "@lucide/svelte/icons/clock";
  import { checkTime } from "$lib/chat/followUps";
  import { t } from "$lib/i18n.svelte";
  import type { FollowUpCheck } from "$lib/api/types";

  // The checks the assistant scheduled for itself in this conversation, one compact line each above the message box,
  // until it runs: "Checking again at 17:35 · Cancel".
  type Props = { checks: FollowUpCheck[]; oncancel: (check: FollowUpCheck) => Promise<void> };
  let { checks, oncancel }: Props = $props();

  let cancelling = $state<string[]>([]);

  async function cancel(check: FollowUpCheck): Promise<void> {
    cancelling = [...cancelling, check.id];
    try {
      await oncancel(check);
    } finally {
      cancelling = cancelling.filter((id) => id !== check.id);
    }
  }
</script>

{#each checks as check (check.id)}
  <p class="follow-up" title={check.label || undefined}>
    <Clock size={12} aria-hidden="true" />
    <span>{t("followUp.at", { time: checkTime(check.due_at) })}</span>
    <span aria-hidden="true">·</span>
    <button type="button" disabled={cancelling.includes(check.id)} onclick={() => cancel(check)}>{t("followUp.cancel")}</button>
  </p>
{/each}

<style>
  .follow-up {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 6px;
    margin: 0 16px 6px;
    color: var(--color-text-faint);
    font-size: var(--font-size-xs);
  }
  button {
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    font: inherit;
    text-decoration: underline;
    cursor: pointer;
  }
  button:hover {
    color: var(--color-text-muted);
  }
  button:disabled {
    cursor: default;
    opacity: 0.6;
  }
</style>
