<script lang="ts">
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { localTime } from "$lib/health";
  import { openable, sourceKey, statusKey, statusTone } from "$lib/approvals";
  import { openConversation } from "$lib/ui/openConversation";
  import SettingsCard from "../Card.svelte";
  import { showsOnAsk, some } from "$lib/settingsShown";

  // Every approval lo9i asked for, newest first, with where it came from and how it was answered, so a request that
  // reached a chat channel can be traced back. Read again on each `approvals` event, never polled.
  const LIMIT = 50;
  const { chats, notices } = useDaemon();
  const approvals = resource((c) => c.approvals.list(LIMIT), ["approvals"]);

  showsOnAsk(
    () =>
      approvals.data &&
      `Latest approvals: ${some(
        approvals.data.map((a) => `${a.tool} ${a.status} ${a.created_at}`),
        10,
      )}`,
  );
</script>

<SettingsCard id="approvals" columns="full" title={t("approvalsCard.title")} sub={t("approvalsCard.sub")}>
  {#if approvals.data === undefined}
    <p class="text-meta">{approvals.error ?? t("common.loading")}</p>
  {:else if approvals.data.length === 0}
    <p class="text-meta">{t("approvalsCard.none")}</p>
  {:else}
    <div class="table" role="table" aria-label={t("approvalsCard.title")}>
      <div class="row head" role="row">
        <span role="columnheader">{t("approvalsCard.when")}</span>
        <span role="columnheader">{t("approvalsCard.from")}</span>
        <span role="columnheader">{t("approvalsCard.asked")}</span>
        <span role="columnheader">{t("approvalsCard.shownOn")}</span>
        <span role="columnheader">{t("approvalsCard.answer")}</span>
      </div>
      {#each approvals.data as a (a.id)}
        {@const thread = openable(a, chats.inboxId)}
        {@const tone = statusTone(a.status)}
        <div class="row" role="row">
          <span class="meta nowrap" role="cell">{localTime(a.created_at)}</span>
          <span class="from" role="cell">
            <span class="kind">{t(sourceKey(a.source.kind))}</span>
            {#if thread}
              <button class="link" onclick={() => openConversation(chats, notices, thread)}
                >{a.source.title || a.source.id || t("approvalsCard.untitled")}</button
              >
            {:else}
              <span class="cut">{a.source.title || a.source.id}</span>
            {/if}
          </span>
          <span class="asked" role="cell" title={a.reason}>
            <strong>{a.tool}</strong>
            {#if a.tainted}<span class="pill pill--warn">{t("approvalsCard.tainted")}</span>{/if}
            <span class="text-meta cut">{a.summary}</span>
          </span>
          <span class="meta" role="cell">{(a.sent_to ?? []).join(", ") || "—"}</span>
          <span class="answer" role="cell">
            <span class={tone ? `pill pill--${tone}` : "pill"} title={a.note || undefined}>{t(statusKey(a.status))}</span>
            {#if a.responded_on}<span class="meta">{a.responded_on}</span>{/if}
          </span>
        </div>
      {/each}
    </div>
  {/if}
</SettingsCard>

<style>
  /* One grid for the header and every row, as the processes' table. */
  .table {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) minmax(0, 2fr) auto auto;
    column-gap: 16px;
    font-size: var(--font-size-sm);
  }
  .row {
    display: grid;
    grid-column: 1 / -1;
    grid-template-columns: subgrid;
    align-items: center;
    padding: 3px 8px;
    border-radius: var(--radius-sm);
  }
  .row:not(.head):hover {
    background: var(--color-bg-hover-ghost);
  }
  .head {
    color: var(--color-text-muted);
    font-size: var(--font-size-xs);
    padding-bottom: 6px;
  }
  .meta {
    color: var(--color-text-muted);
  }
  .nowrap {
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }
  .from,
  .asked,
  .answer {
    display: flex;
    align-items: baseline;
    gap: 6px;
    min-width: 0;
  }
  .kind {
    flex: none;
    color: var(--color-text-muted);
    font-size: var(--font-size-xs);
  }
  .asked strong {
    flex: none;
    font-weight: 600;
  }
  .cut {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .link {
    min-width: 0;
    padding: 0;
    border: 0;
    background: none;
    color: var(--color-text-primary);
    font: inherit;
    text-decoration: underline;
    text-decoration-color: var(--color-border);
    text-underline-offset: 2px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    cursor: pointer;
  }
  .link:hover {
    text-decoration-color: currentColor;
  }
  .answer {
    white-space: nowrap;
  }
  @container card (max-width: 760px) {
    .table {
      grid-template-columns: auto minmax(0, 1fr) auto;
    }
    .row > :nth-child(2),
    .row > :nth-child(4) {
      display: none;
    }
  }
  /* One column wide: what was asked goes under when and how it was answered, each row on its own, so a long answer
     in one doesn't narrow the others. */
  @container card (max-width: 560px) {
    .table {
      display: block;
    }
    .row {
      display: flex;
      flex-wrap: wrap;
      gap: 2px 12px;
    }
    .head {
      display: none;
    }
    .row > .answer {
      margin-left: auto;
    }
    .row > .asked {
      order: 1;
      flex: 0 0 100%;
      flex-wrap: wrap;
    }
    .asked strong {
      flex: 0 1 auto;
      min-width: 0;
      overflow-wrap: anywhere;
    }
  }
</style>
