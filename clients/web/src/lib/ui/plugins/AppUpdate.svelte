<script lang="ts">
  import ArrowUp from "@lucide/svelte/icons/arrow-up";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import type { PluginUpdate } from "$lib/api/types";
  import { useUpdates } from "$lib/availableUpdates.svelte";
  import { useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import { pluginLabel } from "$lib/plugins";
  import { needsValues } from "$lib/pluginUpdates";
  import UpdateValuesDialog from "./UpdateValuesDialog.svelte";

  // On an app's icon in the sidebar while its plugin has a newer version: pressing it updates the plugin there, without
  // going to Plugins. It spins while it updates; a new version that asks for a value opens a dialog for it, and any
  // other failure says why in a notice. At the row's right end, where a conversation's close button is; on the
  // icon's corner while the sidebar shows only icons.
  let { update }: { update: PluginUpdate } = $props();
  const { notices } = useDaemon();
  const updates = useUpdates();

  let busy = $state(false);
  // The plugin whose new version asks for values, with what its update said.
  let asking = $state<{ name: string; reason: string } | null>(null);

  // The name is taken before the update: once it works the plugin leaves the list of updates, which takes this
  // badge away, and its `update` is gone by the time the update returns.
  async function run(): Promise<void> {
    const name = update.name;
    busy = true;
    try {
      await updates.server(name);
      finished(name);
    } catch (e) {
      if (needsValues(e)) asking = { name, reason: describe(e) };
      else notices.report(e);
    } finally {
      busy = false;
    }
  }

  function finished(name: string): void {
    notices.notify(t("pluginsPage.updated", { names: pluginLabel(name) }));
  }

  const hint = $derived(
    busy
      ? t("pluginUpdates.updating", { name: pluginLabel(update.name) })
      : t("pluginUpdates.available", { from: update.installed_version || "–", to: update.version }),
  );
</script>

<button class="app-update" class:busy draggable="false" disabled={busy} title={hint} aria-label={hint} onclick={run}>
  <span class="dot"
    >{#if busy}<LoaderCircle size={12} class="spin" />{:else}<ArrowUp size={12} strokeWidth={3} />{/if}</span
  >
</button>

{#if asking}
  {@const { name, reason } = asking}
  <UpdateValuesDialog
    plugin={name}
    {reason}
    onclose={(updated) => {
      asking = null;
      if (updated) finished(name);
    }}
  />
{/if}

<style>
  .app-update {
    position: absolute;
    top: 50%;
    right: 6px;
    display: grid;
    place-items: center;
    width: 26px;
    height: 26px;
    padding: 0;
    transform: translateY(-50%);
    border: 0;
    border-radius: var(--radius-sm);
    background: none;
    cursor: pointer;
  }
  .app-update:hover:not(.busy) {
    background: var(--color-bg-hover-ghost);
  }
  .app-update.busy {
    cursor: progress;
  }
  .dot {
    display: grid;
    place-items: center;
    width: 18px;
    height: 18px;
    border-radius: var(--radius-full);
    background: var(--glow);
    color: #0b0d12;
  }
  /* Only the icons show: on the icon's corner, as the counts are. */
  :global(.collapsed) .app-update {
    top: 2px;
    right: auto;
    left: calc(50% + 2px);
    width: 18px;
    height: 18px;
    transform: none;
  }
  :global(.collapsed) .app-update:hover:not(.busy) {
    background: none;
  }
  :global(.collapsed) .dot {
    width: 14px;
    height: 14px;
  }
  @media (max-width: 680px) {
    .app-update {
      top: 2px;
      right: auto;
      left: calc(50% + 2px);
      width: 18px;
      height: 18px;
      transform: none;
    }
    .app-update:hover:not(.busy) {
      background: none;
    }
    .dot {
      width: 14px;
      height: 14px;
    }
  }
  .app-update :global(.spin) {
    animation: spin 1s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .app-update :global(.spin) {
      animation: none;
    }
  }
</style>
