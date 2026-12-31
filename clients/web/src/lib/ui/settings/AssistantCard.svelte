<script lang="ts">
  import { Power, RotateCcw } from "@lucide/svelte";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import { putAway } from "$lib/putAway.svelte";
  import { confirmation, type Ending } from "$lib/shutdown";
  import Confirm from "../Confirm.svelte";
  import SettingsCard from "../Card.svelte";
  import AssistantUpdates from "./AssistantUpdates.svelte";
  import SettingRow from "./SettingRow.svelte";
  import { showsOnAsk } from "$lib/settingsShown";

  const { client, notices } = useDaemon();
  const current = resource((c) => c.identity.name(), ["settings"]);
  let name = $state("");
  let message = $state("");

  $effect(() => {
    name = current.data ?? "";
  });

  async function save(e: SubmitEvent): Promise<void> {
    e.preventDefault();
    try {
      message = t("assistant.saved", { name: await client.identity.rename(name) });
    } catch (err) {
      message = describe(err);
    }
  }

  // Whether stopping can work, or asks for the administrator's password first; read when the page opens.
  const host = resource((c) => c.system.host(), []);
  let confirming = $state<Ending | null>(null);
  // A stop that asks for the administrator's password first (`stop_note`) waits for the macOS dialog.
  let askingPassword = $state(false);

  // The notice on every page (ConnectionBanner) says it's coming, with Cancel and Now; one put away shows again, since
  // it's the only answer to having asked here.
  async function end(kind: Ending): Promise<void> {
    askingPassword = kind === "stop" && !!host.data?.stop_note;
    try {
      await (kind === "restart" ? client.system.restart() : client.system.stop());
      putAway.reopen();
    } catch (e) {
      notices.report(e);
    } finally {
      askingPassword = false;
    }
  }

  // Takes the kind as an argument: `{@const kind}` is derived from `confirming`, so read after clearing it, it's
  // null and the restart would become a stop.
  function answer(kind: Ending, yes: boolean): void {
    confirming = null;
    if (yes) void end(kind);
  }

  showsOnAsk(() => current.data && `Assistant's name: ${current.data}`);
</script>

<SettingsCard id="assistant" columns="half" title={t("assistant.title")} sub={t("assistant.sub")}>
  <form onsubmit={save}>
    <SettingRow label={t("assistant.name")}>
      {#snippet hint()}{t("assistant.nameHint")}{/snippet}
      <input class="input name" bind:value={name} placeholder={t("assistant.name")} aria-label={t("assistant.name")} />
      <button class="btn btn--primary btn--sm" type="submit" disabled={!name.trim() || name.trim() === current.data}
        >{t("common.save")}</button
      >
    </SettingRow>
  </form>
  {#if message}<p class="text-meta saved">{message}</p>{/if}
  <AssistantUpdates />
  <SettingRow label={t("assistant.ending")}>
    {#snippet hint()}
      {#if host.data?.stop_refusal}{host.data.stop_refusal}
      {:else if askingPassword}{t("startup.waitingPassword")}
      {:else if host.data?.stop_note}{host.data.stop_note}
      {:else}{t("assistant.endingHint")}{/if}
    {/snippet}
    <button class="btn btn--sm" onclick={() => (confirming = "restart")}><RotateCcw size={14} /> {t("shutdown.restart")}</button>
    <button
      class="btn btn--sm btn--danger"
      onclick={() => (confirming = "stop")}
      disabled={!!host.data?.stop_refusal || askingPassword}
      title={host.data?.stop_refusal || undefined}><Power size={14} /> {t("shutdown.stop")}</button
    >
  </SettingRow>
</SettingsCard>

{#if confirming}
  {@const kind = confirming}
  <Confirm {...confirmation(kind)} onanswer={(yes) => answer(kind, yes)} />
{/if}

<style>
  .name {
    width: 200px;
  }
  .saved {
    margin: -4px 0 0;
  }
</style>
