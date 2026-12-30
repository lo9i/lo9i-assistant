<script lang="ts">
  import { page } from "$app/state";
  import CalendarClock from "@lucide/svelte/icons/calendar-clock";
  import History from "@lucide/svelte/icons/history";
  import Trash2 from "@lucide/svelte/icons/trash-2";
  import type { Job } from "$lib/api/types";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { byNextRun, every, label, local, runsToday, state as jobState, timing } from "$lib/jobs";
  import { t, type Key } from "$lib/i18n.svelte";
  import { markdown } from "$lib/markdown";
  import Markdown from "$lib/ui/Markdown.svelte";
  import Card from "$lib/ui/Card.svelte";
  import CardGrid from "$lib/ui/CardGrid.svelte";
  import Confirm from "$lib/ui/Confirm.svelte";
  import EmptyState from "$lib/ui/EmptyState.svelte";
  import SearchField from "$lib/ui/SearchField.svelte";
  import Toggle from "$lib/ui/Toggle.svelte";
  import TopBar from "$lib/ui/TopBar.svelte";

  const { client, notices } = useDaemon();
  const jobs = resource((c) => c.jobs.list(), ["jobs"]);
  // A job run's notification links here with ?job=<name>&run=<when it started>, opening that run.
  let picked = $state<string | null>(page.url.searchParams.get("job"));
  // The run whose whole reply shows (its record keeps only the end of it), by when it started.
  let opened = $state<string | null>(page.url.searchParams.get("run"));
  let reply = $state<{ at: string; text: string } | null>(null);
  let query = $state("");
  const sorted = $derived(byNextRun(jobs.data ?? []));
  // By title, name or task.
  const shown = $derived(sorted.filter((j) => `${label(j)} ${j.name} ${j.task}`.toLowerCase().includes(query.trim().toLowerCase())));
  let confirming = $state(false);
  const job = $derived(sorted.find((j) => j.name === picked) ?? sorted.at(0));
  const runs = $derived([...(job?.runs ?? [])].reverse());

  const TONES: Record<string, string> = {
    ok: "var(--color-success)",
    failed: "var(--color-danger)",
    "needs attention": "var(--color-warn)",
    "over budget": "var(--color-warn)",
  };

  const STATUSES: Record<string, Key> = {
    ok: "jobsPage.ok",
    failed: "jobsPage.failed",
    "needs attention": "jobsPage.needsAttention",
    "over budget": "jobsPage.overBudget",
  };

  /** A run's status as shown. */
  function statusName(value: string): string {
    return value in STATUSES ? t(STATUSES[value]) : value;
  }

  function last(j: Job): string {
    return j.runs?.at(-1)?.status ?? "";
  }

  // The job of the opened run while it has that run. A string, so the reply is fetched again only when the run
  // opened changes, not on every `jobs` event, which brings a new copy of each job.
  const openedIn = $derived(job && opened && job.runs?.some((r) => r.at === opened) ? job.name : null);

  // Only the answer for the run still opened shows: one opened before it may answer later.
  $effect(() => {
    const name = openedIn;
    const at = opened;
    if (!name || !at) return;
    let current = true;
    client.jobs.runReply(name, at).then(
      (text) => current && (reply = { at, text }),
      (e: unknown) => current && notices.report(e),
    );
    return () => {
      current = false;
    };
  });

  function pick(name: string): void {
    picked = name;
    opened = null;
  }

  function toggle(at: string): void {
    opened = opened === at ? null : at;
  }

  function change(action: () => Promise<unknown>): void {
    action().catch(notices.report);
  }
</script>

<TopBar title={t("jobsPage.title")} />

<div class="cards-page">
  <CardGrid tab="jobs" label={t("jobsPage.title")}>
    <Card id="jobs" title={t("commands.jobs")} sub={t("jobsPage.hint")} columns="rest" flush scrolls>
      {#snippet search()}<SearchField bind:value={query} label={t("jobsPage.search")} />{/snippet}
      {#if jobs.error}
        <p class="error-text pad">{jobs.error}</p>
      {:else if jobs.data?.length === 0}
        <EmptyState icon={CalendarClock} title={t("jobsPage.none")} text={t("jobsPage.noneHint")} />
      {:else if jobs.data && job}
        <table class="data-table data-table--picks">
          <thead
            ><tr
              ><th>{t("tokens.job")}</th><th class="hide-narrow">{t("jobsPage.schedule")}</th><th>{t("jobsPage.state")}</th><th
                class="hide-narrow">{t("jobsPage.lastRun")}</th
              ></tr
            ></thead
          >
          <tbody>
            {#each shown as j (j.name)}
              <tr class:selected={j.name === job.name} onclick={() => pick(j.name)}>
                <td>
                  <span class="state">
                    <button class="row-button" onclick={() => pick(j.name)}>{label(j)}</button>
                    {#if runsToday(j)}<span class="pill pill--accent">{t("home.today")}</span>{/if}
                  </span>
                </td>
                <td class="hide-narrow">{every(j)}</td>
                <td>
                  <span class="state">
                    <span class="status-dot" style:--tone={j.enabled ? "var(--color-success)" : undefined}></span>{jobState(j)}
                  </span>
                </td>
                <td class="hide-narrow">
                  <span class="state">
                    <span class="status-dot" style:--tone={TONES[last(j)]}></span>{last(j) ? statusName(last(j)) : t("jobsPage.notRunYet")}
                  </span>
                </td>
              </tr>
            {:else}
              <tr><td colspan="4" class="text-meta">{t("common.noMatches")}</td></tr>
            {/each}
          </tbody>
        </table>
      {/if}
    </Card>
    {#if job}
      <Card id="job" title={label(job)}>
        {#snippet status()}
          <Toggle
            checked={job.enabled}
            label={job.enabled ? t("jobsPage.pause") : t("jobsPage.resume")}
            onchange={(on) => change(() => client.jobs.setEnabled(job.name, on))}
          />
        {/snippet}
        <div class="prose task">{@html markdown(job.task)}</div>
        <dl class="facts">
          <dt class="micro-label">{t("jobsPage.schedule")}</dt>
          <dd>{every(job)}<span class="text-caption">{timing(job)}</span></dd>
          <dt class="micro-label">{t("jobsPage.state")}</dt>
          <dd>{jobState(job)}</dd>
          <dt class="micro-label">{t("jobsPage.lastRun")}</dt>
          <dd>{last(job) ? statusName(last(job)) : t("jobsPage.notRunYet")}</dd>
        </dl>
        <button class="btn btn--danger btn--sm delete" onclick={() => (confirming = true)}
          ><Trash2 size={14} />{t("jobsPage.delete")}</button
        >
      </Card>
      <Card id="runs" title={t("jobsPage.recentRuns")} sub={t("jobsPage.runsHint")} scrolls>
        {#if runs.length === 0}
          <EmptyState icon={History} title={t("jobsPage.notRunYetTitle")} text={t("jobsPage.notRunYetHint")} />
        {:else}
          <ul class="runs">
            {#each runs as run (run.at)}
              <li class:opened={run.at === opened}>
                <span class="status-dot" style:--tone={TONES[run.status]}></span>
                <div>
                  <button class="run-button" aria-expanded={run.at === opened} onclick={() => toggle(run.at)}>
                    {local(run.at, job.timezone)} · <strong>{statusName(run.status)}</strong>
                  </button>
                  {#if run.at === opened && reply?.at === run.at}
                    <div class="prose reply"><Markdown text={reply.text} /></div>
                  {:else if run.summary}
                    <p class="text-meta">{run.summary}</p>
                  {/if}
                </div>
              </li>
            {/each}
          </ul>
        {/if}
      </Card>
    {:else}
      <Card id="job" title={t("commands.jobs")}>
        <EmptyState icon={CalendarClock} title={t("jobsPage.noneSelected")} text={t("jobsPage.noneSelectedHint")} />
      </Card>
    {/if}
  </CardGrid>
</div>

{#if confirming && job}
  <Confirm
    title={t("skills.deleteTitle", { name: label(job) })}
    text={t("jobsPage.deleteText")}
    action={t("common.delete")}
    onanswer={(yes) => {
      confirming = false;
      if (yes) change(() => client.jobs.delete(job.name));
    }}
  />
{/if}

<style>
  .state {
    display: inline-flex;
    align-items: center;
    gap: 8px;
  }
  .task {
    max-height: 30vh;
    overflow-y: auto;
  }
  dd .text-caption {
    display: block;
  }
  .delete {
    align-self: flex-start;
  }
  .runs {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .runs li {
    display: flex;
    gap: 10px;
    align-items: baseline;
  }
  .runs p {
    margin: 2px 0 0;
  }
  .runs li > div {
    min-width: 0;
  }
  .run-button {
    border: 0;
    background: none;
    padding: 0;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .reply {
    margin-top: 6px;
    overflow-wrap: anywhere;
  }
</style>
