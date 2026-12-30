<script lang="ts">
  import type { PluginRouterSetting } from "$lib/api/types";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import SettingsCard from "../Card.svelte";
  import Toggle from "../Toggle.svelte";

  // A decision model on the user's Ollama says which plugins a message probably needs, and their tools load before the
  // assistant answers (core/plugin_router/). Off until the user turns it on; when it can't answer, nothing changes.
  const { client } = useDaemon();
  const loaded = resource((c) => c.model.pluginRouter(), ["settings"]);
  const s = $derived(loaded.data);
  let error = $state("");

  async function save(change: Partial<PluginRouterSetting>): Promise<void> {
    if (s === undefined) return;
    try {
      await client.model.setPluginRouter({ ...s, ...change });
      error = "";
    } catch (e) {
      error = describe(e);
    }
    loaded.reload();
  }
</script>

<SettingsCard id="plugin-router" columns="half" title={t("pluginRouter.title")} sub={t("pluginRouter.sub")}>
  {#if s === undefined}
    <p class="text-meta">{loaded.error ?? t("common.loading")}</p>
  {:else}
    <div class="row">
      <span class="text-label">{t("pluginRouter.use")}</span>
      <Toggle checked={s.enabled ?? false} label={t("pluginRouter.use")} onchange={(enabled) => save({ enabled })} />
    </div>
    <label class="row">
      <span class="text-label">{t("pluginRouter.url")}</span>
      <input class="input" type="url" value={s.url} onchange={(e) => save({ url: e.currentTarget.value })} />
    </label>
    <label class="row">
      <span class="text-label">{t("pluginRouter.model")}</span>
      <input class="input" type="text" value={s.model} onchange={(e) => save({ model: e.currentTarget.value })} />
    </label>
    <label class="row">
      <span class="text-label">{t("pluginRouter.threshold")}</span>
      <input
        type="range"
        min="0.05"
        max="0.95"
        step="0.05"
        value={s.threshold}
        onchange={(e) => save({ threshold: Number(e.currentTarget.value) })}
      />
      <span class="value">{Math.round((s.threshold ?? 0) * 100)}%</span>
    </label>
    <p class="text-meta">{t("pluginRouter.hint")}</p>
  {/if}
  {#if error}<p class="error-text">{error}</p>{/if}
</SettingsCard>

<style>
  .row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    flex-wrap: wrap;
  }
  .input {
    flex: 1;
    min-width: 120px;
    max-width: 32ch;
  }
  input[type="range"] {
    flex: 1;
    min-width: 120px;
  }
  .value {
    min-width: 3ch;
    font-variant-numeric: tabular-nums;
  }
  .text-meta,
  .error-text {
    margin: 0;
  }
</style>
