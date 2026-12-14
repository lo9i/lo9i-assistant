<script lang="ts">
  import { ChevronDown, ChevronRight } from "@lucide/svelte";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { diskSize } from "$lib/disk";
  import { cpu, kindName, parents, runningFor, visible } from "$lib/processes";
  import type { ProcessRow } from "$lib/api/types";
  import SettingsCard from "../Card.svelte";

  // lo9i's processes as a tree: the daemon and what it started, and the coding agents' workers, which lo9i starts
  // detached, as roots of their own. CPU use is only measured between two readings, so the tree is read again every
  // few seconds while the card shows and the page is in front, the one thing here no event could say.
  const REFRESH_MS = 4000;
  const { client, notices } = useDaemon();
  const tree = resource((c) => c.processes.tree(), []);
  let collapsed = $state(new Set<number>());
  // The command shown whole, and the row whose Kill waits for the user to confirm.
  let expanded = $state<number | null>(null);
  let confirming = $state<number | null>(null);
  let killing = $state<number | null>(null);
  const rows = $derived(tree.data ? visible(tree.data.processes, collapsed) : []);
  const folding = $derived(tree.data ? parents(tree.data.processes) : new Set<number>());

  $effect(() => {
    const timer = setInterval(() => {
      if (!document.hidden) tree.refresh();
    }, REFRESH_MS);
    return () => clearInterval(timer);
  });

  function fold(pid: number): void {
    const next = new Set(collapsed);
    if (!next.delete(pid)) next.add(pid);
    collapsed = next;
  }

  async function kill(row: ProcessRow): Promise<void> {
    confirming = null;
    killing = row.pid;
    try {
      const ended = await client.processes.kill(row.pid, row.started_at);
      notices.notify(t(ended.how === "killed" ? "processes.killed" : "processes.terminated", { name: row.label, pid: row.pid }));
    } catch (e) {
      notices.report(e);
    } finally {
      killing = null;
      tree.refresh();
    }
  }
</script>

<SettingsCard id="processes" title={t("processes.title")} sub={t("processes.sub")}>
  {#snippet status()}
    {#if tree.data}
      <span class="pill"
        >{t("processes.total", {
          count: tree.data.processes.length,
          cpu: cpu(tree.data.cpu_percent),
          memory: diskSize(tree.data.rss),
        })}</span
      >
    {/if}
  {/snippet}
  {#if tree.data === undefined}
    <p class="text-meta">{tree.error ?? t("common.loading")}</p>
  {:else}
    <div class="table" role="table" aria-label={t("processes.title")}>
      <div class="row head" role="row">
        <span role="columnheader">{t("processes.process")}</span>
        <span role="columnheader">{t("processes.command")}</span>
        <span role="columnheader" class="num">{t("processes.pid")}</span>
        <span role="columnheader" class="num">{t("processes.cpu")}</span>
        <span role="columnheader" class="num">{t("processes.memory")}</span>
        <span role="columnheader" class="num">{t("processes.running")}</span>
        <span role="columnheader"></span>
      </div>
      {#each rows as row (row.pid)}
        <div class="row" role="row" class:confirming={confirming === row.pid}>
          <span class="what" role="cell" style="padding-left: {row.depth * 14}px">
            {#if folding.has(row.pid)}
              <button
                class="fold"
                aria-label={t(collapsed.has(row.pid) ? "processes.expand" : "processes.collapse")}
                onclick={() => fold(row.pid)}
              >
                {#if collapsed.has(row.pid)}<ChevronRight size={12} />{:else}<ChevronDown size={12} />{/if}
              </button>
            {:else}
              <span class="fold"></span>
            {/if}
            <span class="name">
              <strong>{row.label}</strong>
              {#if row.kind !== "command"}<span class="kind">{kindName(row.kind)}</span>{/if}
              {#if row.detail}<span class="text-meta detail" title={row.detail}>{row.detail}</span>{/if}
            </span>
          </span>
          <button
            class="command"
            class:whole={expanded === row.pid}
            role="cell"
            title={row.command}
            onclick={() => (expanded = expanded === row.pid ? null : row.pid)}>{row.command}</button
          >
          <span class="num meta" role="cell">{row.pid}</span>
          <span class="num" role="cell">{cpu(row.cpu_percent)}</span>
          <span class="num" role="cell">{diskSize(row.rss)}</span>
          <span class="num meta" role="cell">{runningFor(row.running_seconds)}</span>
          <span class="action" role="cell">
            {#if !row.killable}
              <span></span>
            {:else if confirming === row.pid}
              <span class="ask">{t("processes.confirm")}</span>
              <button class="btn btn--danger btn--sm" onclick={() => kill(row)}>{t("processes.kill")}</button>
              <button class="btn btn--ghost btn--sm" onclick={() => (confirming = null)}>{t("common.cancel")}</button>
            {:else}
              <button class="btn btn--ghost btn--sm" disabled={killing === row.pid} onclick={() => (confirming = row.pid)}
                >{killing === row.pid ? t("processes.killing") : t("processes.kill")}</button
              >
            {/if}
          </span>
        </div>
      {/each}
    </div>
  {/if}
</SettingsCard>

<style>
  .table {
    display: flex;
    flex-direction: column;
    margin-top: -12px;
    font-size: var(--font-size-sm);
  }
  .row {
    display: grid;
    grid-template-columns: minmax(10rem, 1.1fr) minmax(0, 2fr) 4.5em 4em 5.5em 6em minmax(4.5rem, auto);
    align-items: center;
    gap: 10px;
    padding: 3px 8px;
    border-radius: var(--radius-sm);
  }
  .row:not(.head):hover,
  .row.confirming {
    background: var(--color-bg-hover-ghost);
  }
  .head {
    color: var(--color-text-muted);
    font-size: var(--font-size-xs);
    padding-bottom: 6px;
  }
  .what {
    display: flex;
    align-items: center;
    gap: 4px;
    min-width: 0;
  }
  .fold {
    flex: none;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 16px;
    height: 16px;
    padding: 0;
    border: 0;
    background: none;
    color: var(--color-text-muted);
    cursor: pointer;
  }
  span.fold {
    cursor: default;
  }
  .name {
    display: flex;
    align-items: baseline;
    gap: 6px;
    min-width: 0;
  }
  .name strong {
    font-weight: 600;
    white-space: nowrap;
  }
  .kind {
    flex: none;
    color: var(--color-text-muted);
    font-size: var(--font-size-xs);
  }
  .detail {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .command {
    min-width: 0;
    padding: 0;
    border: 0;
    background: none;
    color: var(--color-text-muted);
    font-family: var(--font-mono);
    font-size: var(--font-size-xs);
    text-align: left;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    cursor: pointer;
  }
  .command.whole {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  .num {
    font-variant-numeric: tabular-nums;
    text-align: right;
    white-space: nowrap;
  }
  .meta {
    color: var(--color-text-muted);
  }
  .action {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 6px;
  }
  .ask {
    white-space: nowrap;
  }
  @media (max-width: 760px) {
    .row {
      grid-template-columns: minmax(0, 1fr) 4em 5.5em minmax(4.5rem, auto);
    }
    .command,
    .row > :nth-child(3),
    .row > :nth-child(6) {
      display: none;
    }
  }
</style>
