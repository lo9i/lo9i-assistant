<script lang="ts">
  import { updated } from "$app/state";
  import Copy from "@lucide/svelte/icons/copy";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import OctagonAlert from "@lucide/svelte/icons/octagon-alert";
  import Power from "@lucide/svelte/icons/power";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import WifiOff from "@lucide/svelte/icons/wifi-off";
  import X from "@lucide/svelte/icons/x";
  import { DaemonUnavailableError } from "$lib/api/errors";
  import { external, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { putAway, type PutAway } from "$lib/putAway.svelte";
  import {
    answerable,
    coming as comingOf,
    comingText,
    noticeShown,
    pendingDetail,
    pendingTitle,
    stillPutAway,
    type Coming,
  } from "$lib/shutdown";
  import { GIVE_UP_MS, startHelp, type StartHelp } from "$lib/startByHand";

  // Says, on every page, what the daemon is up to when the page can't simply go on: a restart or stop coming (an
  // `ending` event, whoever asked for it), the daemon away while its event stream is lost (a restart, a computer
  // that slept), and a new version of this page (an update installed, the web app built again: the build this tab
  // runs is no longer the one the daemon serves). The pages load again by themselves when the stream opens again.
  let { name }: { name: string } = $props();
  const { client, hub, notices } = useDaemon();
  const connection = external(hub.subscribeConnection, hub.getConnection);
  let coming = $state<Coming | null>(null);
  let newVersion = $state(false);
  // The notice the user put away, so it no longer covers the message box: until what it says changes (another kind
  // of ending, taken back, the daemon back, a newer build). Asking for the same restart again while it's pending doesn't
  // bring it back, unless it's asked for in this tab's Assistant card: the sidebar's badge says it's still coming, and
  // opens it again.
  let dismissed = $state("");
  const shown = $derived(noticeShown(connection.current === "lost", coming, newVersion));
  $effect(() => {
    dismissed = stillPutAway(shown, dismissed);
  });
  // What the sidebar's badge shows while the notice is put away, and how it brings it back.
  $effect(() => {
    putAway.current = shown && shown === dismissed ? awayAs() : null;
  });
  putAway.reopen = () => (dismissed = "");

  function awayAs(): PutAway {
    if (connection.current === "lost") return { kind: "lost", label: t("banner.reconnecting"), waiting: 0 };
    if (coming?.ending === "stop") return { kind: "stop", label: t("banner.tag.stop"), waiting: coming.waiting };
    if (coming) return { kind: "restart", label: t("banner.tag.restart"), waiting: coming.waiting };
    return { kind: "fresh", label: t("banner.tag.fresh"), waiting: 0 };
  }

  // The event says what's coming at once; who asked, when, and the queued messages come from the daemon after it.
  $effect(() => {
    void pending();
    return hub.on(["ending"], (data) => {
      coming = comingOf(data);
      if (coming) void pending();
    });
  });
  // How many runs and queued messages it still waits for; once none, it's going ahead and what's coming stays.
  $effect(() => hub.on(["run_finished", "queued_messages"], () => void (coming && pending())));

  /** A restart or stop asked for before this page loaded, or the runs it waits for now. */
  async function pending(): Promise<void> {
    try {
      const found = comingOf(await client.system.ending());
      if (found) coming = found;
    } catch (e) {
      // Unreachable: the banner says so already, and this is read again when the stream opens.
      if (!(e instanceof DaemonUnavailableError)) notices.report(e);
    }
  }
  // While it waits: Cancel keeps the daemon running (not for an installed update), Now cancels the runs so it goes
  // ahead.
  let answering = $state(false);
  async function answer(act: () => Promise<unknown>, after: () => void): Promise<void> {
    answering = true;
    try {
      await act();
      after();
    } catch (e) {
      notices.report(e);
      void pending();
    } finally {
      answering = false;
    }
  }
  const takeBack = () =>
    answer(
      () => client.system.takeBackEnding(),
      () => (coming = null),
    );
  const now = () =>
    answer(
      () => client.system.endNow(),
      () => {},
    );

  // Away longer than a restart takes: it may have failed to start again, so the notice says how to start it by hand
  // (read while it's reachable, as it can't be asked once it's away). The stream keeps reconnecting meanwhile, and the
  // notice goes once it opens.
  let help = $state<StartHelp>(startHelp(null, null));
  let gaveUp = $state(false);
  async function readHelp(): Promise<void> {
    const [startup, logs] = await Promise.allSettled([client.system.startup(), client.logs.options()]);
    help = startHelp(startup.status === "fulfilled" ? startup.value : null, logs.status === "fulfilled" ? logs.value : null);
  }
  void readHelp();
  $effect(() => {
    if (connection.current !== "lost") {
      gaveUp = false;
      return;
    }
    const timer = setTimeout(() => (gaveUp = true), GIVE_UP_MS);
    return () => clearTimeout(timer);
  });
  async function copyCommand(): Promise<void> {
    try {
      await navigator.clipboard.writeText(help.command);
      notices.notify(t("channelSetup.copied"));
    } catch (e) {
      notices.report(e);
    }
  }

  // Asks for the build's version.json, which a new build replaces: no polling, once per reconnection (an update
  // restarts the daemon) and when the daemon says the web app was built again (`web_build`).
  function checkVersion(): void {
    void updated.check().then((changed) => (newVersion = changed));
  }
  $effect(() => hub.on(["web_build"], checkVersion));
  $effect(() =>
    hub.onReconnect(() => {
      coming = null;
      void pending();
      void readHelp();
      checkVersion();
    }),
  );
</script>

{#snippet dismiss()}
  <button class="dismiss" aria-label={t("common.dismiss")} title={t("common.dismiss")} onclick={() => (dismissed = shown)}>
    <X size={14} />
  </button>
{/snippet}

{#if shown && shown === dismissed}
  <!-- Put away: the badge on the assistant's mark in the sidebar says it's still there (putAway). -->
{:else if connection.current === "lost" && gaveUp && coming?.ending !== "stop"}
  <div class="banner surface--glass failed" role="alert">
    <OctagonAlert size={16} />
    <div class="help">
      <span><strong>{t("banner.notResponding", { name })}</strong> {t("banner.notRespondingHint")}</span>
      <div class="command">
        <code>{help.command}</code>
        <button class="dismiss" aria-label={t("thread.copy")} title={t("thread.copy")} onclick={copyCommand}>
          <Copy size={13} />
        </button>
      </div>
      {#if help.logs}<span class="detail">{t("banner.logsAt")} <code>{help.logs}</code></span>{/if}
    </div>
    <span class="spin" title={t("banner.reconnecting")}><LoaderCircle size={16} /></span>
    {@render dismiss()}
  </div>
{:else if connection.current === "lost"}
  <div class="banner surface--glass" role="status" aria-live="polite">
    {#if coming?.ending === "stop"}
      <Power size={16} />
      <span><strong>{t("banner.stopped", { name })}</strong> {t("banner.stoppedHint")}</span>
    {:else if coming}
      <RefreshCw size={16} />
      <span><strong>{t("banner.restarting", { name })}</strong> {t("banner.reconnecting")}</span>
    {:else}
      <WifiOff size={16} />
      <span><strong>{t("banner.unreachable", { name })}</strong> {t("banner.unreachableHint")}</span>
    {/if}
    <span class="spin"><LoaderCircle size={16} /></span>
    {@render dismiss()}
  </div>
{:else if coming}
  <div class="banner surface--glass" role="status" aria-live="polite">
    <RefreshCw size={16} />
    <span>
      <strong>{pendingTitle(coming)}</strong>
      {comingText(name, coming)}
      {#if pendingDetail(coming)}<span class="detail">{pendingDetail(coming)}</span>{/if}
    </span>
    {#if answerable(coming).cancel}
      <button class="btn btn--sm btn--ghost" onclick={takeBack} disabled={answering}>{t("common.cancel")}</button>
    {/if}
    {#if answerable(coming).now}
      <button class="btn btn--sm btn--danger" onclick={now} disabled={answering}>{t("banner.now")}</button>
    {/if}
    {@render dismiss()}
  </div>
{:else if newVersion}
  <div class="banner surface--glass fresh" role="status" aria-live="polite">
    <RefreshCw size={16} />
    <span><strong>{t("banner.newVersion", { name })}</strong> {t("banner.reloadToUse")}</span>
    <button class="btn btn--sm btn--primary" onclick={() => location.reload()}>{t("banner.reload")}</button>
    {@render dismiss()}
  </div>
{/if}

<style>
  .banner {
    position: fixed;
    bottom: 24px;
    left: 50%;
    transform: translateX(-50%);
    z-index: var(--z-popover);
    display: flex;
    align-items: center;
    gap: 10px;
    max-width: calc(100vw - 32px);
    padding: 10px 10px 10px 16px;
    border-color: color-mix(in srgb, var(--color-warn) 45%, var(--surface-glass-border));
    color: var(--color-warn);
    font-size: var(--font-size-sm);
    animation: drop 0.18s ease;
  }
  .fresh {
    border-color: color-mix(in srgb, var(--color-accent) 45%, var(--surface-glass-border));
    color: var(--color-accent);
  }
  .failed {
    align-items: flex-start;
    border-color: color-mix(in srgb, var(--color-danger) 45%, var(--surface-glass-border));
    color: var(--color-danger);
  }
  .failed .spin {
    color: var(--color-text-muted);
  }
  .help {
    display: flex;
    flex-direction: column;
    gap: 6px;
    min-width: 0;
  }
  .command {
    display: flex;
    align-items: center;
    gap: 4px;
  }
  code {
    font-family: var(--font-mono);
    font-size: var(--font-size-xs);
    color: var(--color-text-primary);
    overflow-wrap: anywhere;
  }
  .command code {
    padding: 3px 8px;
    border-radius: 6px;
    background: var(--color-bg-hover-ghost);
  }
  .dismiss {
    display: grid;
    place-items: center;
    flex: none;
    width: 26px;
    height: 26px;
    border: 0;
    border-radius: 50%;
    background: none;
    color: var(--color-text-muted);
    cursor: pointer;
  }
  .dismiss:hover {
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-primary);
  }
  strong {
    font-weight: 600;
  }
  .detail {
    color: var(--color-text-muted);
  }
  span {
    color: var(--color-text-primary);
  }
  .spin {
    display: inline-flex;
    color: var(--color-warn);
    animation: spin 0.9s linear infinite;
  }
  @keyframes drop {
    from {
      transform: translate(-50%, 8px);
      opacity: 0;
    }
  }
</style>
