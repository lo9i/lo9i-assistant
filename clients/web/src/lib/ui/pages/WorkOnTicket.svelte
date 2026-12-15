<script lang="ts">
  import { t } from "$lib/i18n.svelte";
  import { ticketPreview, type Ticket } from "$lib/pages";
  import Modal from "$lib/ui/Modal.svelte";

  // A page asked to work on a ticket (lib/pages.ts, HAND_TO_AGENT): the app asks here, where the page's scripts can't
  // reach, so nothing reaches the agent unless the user says so.
  type Props = { ticket: Ticket; agent: string; folder: string; onanswer: (yes: boolean) => void };
  let { ticket, agent, folder, onanswer }: Props = $props();
  const preview = $derived(ticketPreview(ticket.text));
</script>

<Modal title={t("pagesPage.workOnTicket", { key: ticket.key })} width={460} onclose={() => onanswer(false)}>
  <p class="title">
    {#if ticket.url}
      <a href={ticket.url} target="_blank" rel="noopener noreferrer">{ticket.title}</a>
    {:else}
      {ticket.title}
    {/if}
  </p>
  <p class="text-caption meta">{ticket.tracker} · <span class="mono">{ticket.key}</span></p>
  <p class="text-label preview" class:none={!preview}>{preview || t("pagesPage.noText")}</p>
  <p class="text-caption">{t("pagesPage.workOnTicketIn", { agent, folder })}</p>
  {#snippet footer()}
    <button class="btn btn--ghost" onclick={() => onanswer(false)}>{t("common.cancel")}</button>
    <!-- svelte-ignore a11y_autofocus -->
    <button class="btn btn--primary" onclick={() => onanswer(true)} autofocus>{t("pagesPage.workOnIt")}</button>
  {/snippet}
</Modal>

<style>
  .title {
    margin: 0;
    font-weight: 600;
    line-height: 1.35;
    overflow-wrap: anywhere;
  }
  .title a {
    color: inherit;
  }
  .meta {
    margin: 2px 0 12px;
  }
  .mono {
    font-family: var(--font-mono);
  }
  .preview {
    margin: 0 0 12px;
    padding: 10px 12px;
    border-radius: var(--radius-sm);
    background: var(--color-bg-hover-ghost);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    max-height: 9.5em;
    overflow: hidden;
  }
  .preview.none {
    color: var(--color-text-faint);
  }
</style>
