<script lang="ts">
  import { ChevronDown, ChevronRight } from "@lucide/svelte";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { diskSize } from "$lib/disk";
  import { cpu, kindName, parents, runningFor, visible } from "$lib/processes";
  import type { ProcessRow } from "$lib/api/types";
  import SettingsCard from "../Card.svelte";
  import { showsOnAsk, some } from "$lib/settingsShown";

  // lo9i's processes as a tree: the daemon and what it started, and the coding agents' workers, which lo9i starts
  // detached, as roots of their own. CPU use is only measured between two readings, so the tree is read again every
  // few seconds while the card shows and the page is in front, the one thing here no event could say.
  const REFRESH_MS = 4000;
  const { client, notices } = useDaemon();
  const tree = resource((c) => c.processes.tree(), []);
  // Rows open only when the user opens them: the card shows just the top-level processes at first, and new ones come folded.
  let expanded = $state(new Set<number>());
  // The command of the row pointed at, or whose name has the keyboard's focus, shown whole under it; the row whose Kill waits for
  // the user to confirm.
  let tip = $state<{ pid: number; command: string; x: number; y: number } | null>(null);
  let confirming = $state<number | null>(null);
  let killing = $state<number | null>(null);
  const folding = $derived(tree.data ? parents(tree.data.processes) : new Set<number>());
  const collapsed = $derived(new Set([...folding].filter((pid) => !expanded.has(pid))));
  const rows = $derived(tree.data ? visible(tree.data.processes, collapsed) : []);

  $effect(() => {
    const timer = setInterval(() => {
      if (!document.hidden) tree.refresh();
    }, REFRESH_MS);
    return () => clearInterval(timer);
  });

  function showCommand(row: ProcessRow, target: EventTarget | null): void {
    if (!(target instanceof HTMLElement)) return;
    const r = target.getBoundingClientRect();
    tip = { pid: row.pid, command: row.command, x: r.left, y: r.bottom + 6 };
  }

  function fold(pid: number): void {
    const next = new Set(expanded);
    if (!next.delete(pid)) next.add(pid);
    expanded = next;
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

  showsOnAsk(
    () =>
      tree.data &&
      `lo9i's processes: ${tree.data.processes.length}, CPU ${tree.data.cpu_percent}%, memory ${diskSize(tree.data.rss)}. In the list: ${some(
        rows.map((p) => `${p.label} (pid ${p.pid}, ${diskSize(p.rss)})`),
        15,
      )}`,
  );
</script>

<SettingsCard id="processes" columns="full" title={t("processes.title")} sub={t("processes.sub")}>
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
        <span role="columnheader" class="num">{t("processes.pid")}</span>
        <span role="columnheader" class="num">{t("processes.cpu")}</span>
        <span role="columnheader" class="num">{t("processes.memory")}</span>
        <span role="columnheader" class="num">{t("processes.running")}</span>
        <span role="columnheader"></span>
      </div>
      {#each rows as row (row.pid)}
        <!-- The whole row shows its command when pointed at; the keyboard reaches it through the name. -->
        <!-- svelte-ignore a11y_no_static_element_interactions, a11y_interactive_supports_focus -->
        <div
          class="row"
          role="row"
          class:confirming={confirming === row.pid}
          onmouseenter={(e) => showCommand(row, e.currentTarget)}
          onmouseleave={() => (tip = null)}
        >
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
            <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
            <span
              class="name"
              tabindex="0"
              aria-describedby={tip?.pid === row.pid ? "process-command" : undefined}
              onfocus={(e) => showCommand(row, e.currentTarget)}
              onblur={() => (tip = null)}
            >
              <strong>{row.label}</strong>
              {#if row.kind !== "command"}<span class="kind">{kindName(row.kind)}</span>{/if}
              {#if row.detail}<span class="text-meta detail">{row.detail}</span>{/if}
            </span>
          </span>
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

{#if tip}
  <div id="process-command" class="command-tip" role="tooltip" style="left: {tip.x}px; top: {tip.y}px">{tip.command}</div>
{/if}

<style>
  /* One grid for the header and every row: each row takes its columns from the table (subgrid), so the last
     column, as wide as the widest Kill or confirmation in it, is the same width on every row and each header sits
     over its values, the daemon's row without a Kill included. */
  .table {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto auto auto auto;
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
    overflow: hidden;
  }
  /* A deep row's name is cut short in its own column instead of running over the numbers beside it, after the
     detail, which takes only the room left and gives it up first. */
  .name strong {
    flex: 0 1 auto;
    min-width: 0;
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .kind {
    flex: none;
    color: var(--color-text-muted);
    font-size: var(--font-size-xs);
  }
  .detail {
    flex: 1 1 0;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .name:focus-visible {
    outline: 2px solid color-mix(in srgb, var(--color-text-primary) 40%, transparent);
    outline-offset: 2px;
    border-radius: 2px;
  }
  .command-tip {
    position: fixed;
    z-index: 100;
    max-width: min(640px, calc(100vw - 32px));
    padding: 6px 10px;
    border: 1px solid var(--color-border);
    border-radius: 8px;
    background: var(--color-bg-page);
    box-shadow: var(--shadow-popover);
    color: var(--color-text-primary);
    font-family: var(--font-mono);
    font-size: var(--font-size-xs);
    line-height: 1.4;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    pointer-events: none;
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
  @container card (max-width: 760px) {
    .table {
      grid-template-columns: minmax(0, 1fr) auto auto auto;
    }
    .row > :nth-child(2),
    .row > :nth-child(5) {
      display: none;
    }
  }
  /* One column wide: the name takes the room of its kind. */
  @container card (max-width: 440px) {
    .table {
      column-gap: 8px;
    }
    .kind {
      display: none;
    }
  }
</style>
