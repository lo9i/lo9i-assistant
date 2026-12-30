<script lang="ts">
  import { resolve } from "$app/paths";
  import Bell from "@lucide/svelte/icons/bell";
  import BellOff from "@lucide/svelte/icons/bell-off";
  import CircleCheck from "@lucide/svelte/icons/circle-check";
  import type { Alert } from "$lib/api/types";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { doctorProblem } from "$lib/doctor";
  import { localTime } from "$lib/health";
  import { t, type Key } from "$lib/i18n.svelte";
  import Card from "$lib/ui/Card.svelte";
  import CardGrid from "$lib/ui/CardGrid.svelte";
  import Confirm from "$lib/ui/Confirm.svelte";
  import EmptyState from "$lib/ui/EmptyState.svelte";
  import TopBar from "$lib/ui/TopBar.svelte";

  const { client, notices } = useDaemon();
  // Failures are stored with the servers and skills, the health check's with its reports, and the briefing's and
  // reviews' with them, so their events refresh the list.
  const alerts = resource((c) => c.alerts.list(), ["mcp", "skills", "doctor", "proactive"]);
  // The briefing's and reviews' alerts, named after the work that failed.
  const WORK: Record<string, Key> = {
    briefing: "alerts.briefing",
    nightly: "alerts.nightlyReview",
    weekly: "alerts.weeklyReview",
  };
  let picked = $state<string | null>(null);
  let clearing = $state(false);
  // Until one is picked: the newest.
  const alert = $derived(alerts.data?.find((a) => key(a) === picked) ?? alerts.data?.[0]);

  function key(a: Alert): string {
    return `${a.area}/${a.name}`;
  }

  /** A health check's alert names a cause by its id: its title is what to show. The briefing's or a review's, the work. */
  function label(a: Alert): string {
    if (a.area === "proactive") return WORK[a.name] ? t(WORK[a.name]) : a.name;
    return a.title || a.name;
  }

  function kind(a: Alert): string {
    if (a.area === "proactive") return t("alerts.briefingAndReviews");
    return a.area === "mcp" ? t("plugins.kinds.server") : a.area === "skill" ? t("plugins.kinds.skill") : t("alerts.healthCheck");
  }

  /** Failures in a row, that a remote server waits for the user to sign in again, the health check's change, or that
   * the briefing or a review failed. */
  function problem(a: Alert): string {
    if (a.area === "doctor") return doctorProblem(a);
    if (a.area === "proactive") return t("alerts.failedLastTime");
    return a.kind === "signed_out" ? t("alerts.signInAgain") : t("alerts.inARow", { count: a.failures });
  }

  function pill(a: Alert): string {
    if (a.area === "proactive") return t("alerts.failed");
    if (a.area === "doctor") return a.kind === "context" ? t("alerts.large") : a.kind === "new" ? t("alerts.new") : t("alerts.growing");
    return a.kind === "signed_out" ? t("alerts.signedOut") : t("skills.failing");
  }

  /** The briefing's and reviews' settings, for the briefing or a review. */
  function href(a: Alert): string {
    if (a.area === "proactive") return `${resolve("/settings")}#briefing`;
    if (a.area === "doctor") return a.kind === "context" ? resolve("/doctor") : `${resolve("/doctor")}?c=${encodeURIComponent(a.name)}`;
    return `${a.area === "mcp" ? resolve("/mcp") : resolve("/skills")}?s=${encodeURIComponent(a.name)}`;
  }

  async function dismiss(a: Alert): Promise<void> {
    try {
      await client.alerts.dismiss(a.area, a.name);
    } catch (e) {
      notices.report(e);
    }
  }
  async function dismissAll(): Promise<void> {
    clearing = false;
    try {
      // One at a time: the health check's alerts share one record, so dismissing them at once loses some.
      for (const a of [...(alerts.data ?? [])]) await client.alerts.dismiss(a.area, a.name);
    } catch (e) {
      notices.report(e);
    }
  }
</script>

<TopBar title={t("nav.alerts")}>
  {#snippet actions()}
    {#if alerts.data?.length}
      <button class="btn btn--ghost" onclick={() => (clearing = true)}
        ><BellOff size={16} /><span class="hide-narrow">{t("alerts.dismissAll")}</span></button
      >
    {/if}
  {/snippet}
</TopBar>

{#if clearing}
  <Confirm
    title={t("alerts.dismissAllTitle")}
    text={t("alerts.dismissAllText")}
    action={t("alerts.dismissAll")}
    onanswer={(yes) => (yes ? dismissAll() : (clearing = false))}
  />
{/if}

<div class="cards-page">
  <CardGrid tab="alerts" label={t("nav.alerts")}>
    <Card id="alerts" title={t("alerts.title")} sub={t("alerts.hint")} columns="rest" flush scrolls>
      {#snippet status()}{#if alerts.data}<span class="pill">{alerts.data.length}</span>{/if}{/snippet}
      {#if alerts.error}
        <p class="error-text pad">{alerts.error}</p>
      {:else if alerts.data?.length === 0}
        <EmptyState icon={CircleCheck} title={t("alerts.nothing")} text={t("alerts.nothingHint")} />
      {:else if alerts.data && alert}
        <table class="data-table data-table--picks">
          <thead
            ><tr
              ><th>{t("alerts.name")}</th><th class="hide-narrow">{t("alerts.kind")}</th><th>{t("alerts.problem")}</th><th
                class="hide-narrow">{t("alerts.when")}</th
              ></tr
            ></thead
          >
          <tbody>
            {#each alerts.data as a (key(a))}
              <tr class:selected={key(a) === key(alert)} onclick={() => (picked = key(a))}>
                <td><button class="row-button" onclick={() => (picked = key(a))}>{label(a)}</button></td>
                <td class="text-label hide-narrow">{kind(a)}</td>
                <td class="text-label">{problem(a)}</td>
                <td class="text-label hide-narrow">{localTime(a.at)}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      {/if}
    </Card>
    {#if alert}
      <Card id="alert" title={label(alert)}>
        {#snippet status()}<span class="pill pill--danger">{pill(alert)}</span>{/snippet}
        <dl class="facts">
          <dt class="micro-label">{t("alerts.kind")}</dt>
          <dd>{kind(alert)}</dd>
          <dt class="micro-label">{t("alerts.problem")}</dt>
          <dd>{problem(alert)}</dd>
          <dt class="micro-label">{t("alerts.when")}</dt>
          <dd>{localTime(alert.at)}</dd>
        </dl>
        <pre class="error">{alert.error}</pre>
        <div class="actions">
          <a class="btn btn--neutral btn--sm" href={href(alert)}>{t("common.open")}</a>
          <button class="btn btn--ghost btn--sm" onclick={() => dismiss(alert)}>{t("common.dismiss")}</button>
        </div>
      </Card>
    {:else}
      <Card id="alert" title={t("nav.alerts")}>
        <EmptyState icon={Bell} title={t("alerts.noneSelected")} text={t("alerts.noneSelectedHint")} />
      </Card>
    {/if}
  </CardGrid>
</div>

<style>
  .error {
    margin: 0;
    padding: 12px;
    max-height: 240px;
    overflow: auto;
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--color-danger) 8%, transparent);
    color: var(--color-text-primary);
    font-size: var(--font-size-xs);
    white-space: pre-wrap;
    word-break: break-word;
  }
  .actions {
    display: flex;
    gap: 8px;
  }
</style>
