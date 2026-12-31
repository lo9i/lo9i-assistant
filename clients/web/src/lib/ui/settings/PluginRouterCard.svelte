<script lang="ts">
  import { untrack } from "svelte";
  import type { ModelOption, PluginRouterSetting } from "$lib/api/types";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import SettingsCard from "../Card.svelte";
  import Toggle from "../Toggle.svelte";
  import ModelSelect from "./ModelSelect.svelte";
  import ProviderSelect from "./ProviderSelect.svelte";
  import { onOff, showsOnAsk } from "$lib/settingsShown";

  // The third model beside the main and worker ones: a decision model that says which plugins a message probably needs,
  // whose tools load before the assistant answers (core/plugin_router/). Off until the user turns it on; when it can't
  // answer, nothing changes.
  const { client } = useDaemon();
  const loaded = resource((c) => c.model.pluginRouter(), ["settings"]);
  const providers = resource((c) => c.model.providers(), ["settings"]);
  const s = $derived(loaded.data);
  const deciding = $derived((providers.data ?? []).filter((p) => p.decides));
  let form = $state<Required<PluginRouterSetting> | null>(null);
  let options = $state<ModelOption[]>([]);
  let listing = $state("");
  let message = $state("");
  let testing = $state(false);

  // The form starts from what's in use, and follows it when it changes elsewhere.
  $effect(() => {
    if (s) form = { ...s, model: s.model || untrack(suggested) };
  });

  /** The model to start with where none is picked: the daemon lists it first. */
  function suggested(): string {
    return options[0]?.id ?? "";
  }

  async function loadModels(provider: string): Promise<void> {
    try {
      options = await client.model.decisionModels(provider);
      listing = options.length ? "" : t("pluginRouter.none");
    } catch (e) {
      options = [];
      listing = describe(e);
    }
    if (form && !form.model) form.model = suggested();
  }

  // Again when the provider changes, and when the settings do: its address may have.
  const provider = $derived(form?.provider);
  $effect(() => {
    void s;
    if (provider) untrack(() => loadModels(provider));
  });

  function choose(id: string): void {
    if (form) form = { ...form, provider: id, model: "" };
  }

  async function save(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    if (!form) return;
    testing = true;
    message = form.enabled ? t("pluginRouter.testing") : "";
    try {
      const { problem } = await client.model.setPluginRouter(form);
      message = problem
        ? t("pluginRouter.savedWithProblem", { problem })
        : t(form.enabled ? "pluginRouter.saved" : "pluginRouter.savedOff");
    } catch (e) {
      message = describe(e);
    } finally {
      testing = false;
    }
    loaded.reload();
  }

  showsOnAsk(
    () =>
      loaded.data &&
      `Loading plugins ahead: ${onOff(loaded.data.enabled)}, model ${loaded.data.model || "none"}, threshold ${loaded.data.threshold}`,
  );
</script>

<SettingsCard id="plugin-router" columns="half" title={t("pluginRouter.title")} sub={t("pluginRouter.sub")}>
  {#snippet status()}
    {#if s}<span class="pill" class:pill--accent={s.enabled}>{t(s.enabled ? "pluginRouter.on" : "pluginRouter.off")}</span>{/if}
  {/snippet}
  {#if form === null}
    <p class="text-meta">{loaded.error ?? t("common.loading")}</p>
  {:else}
    <form class="fields" onsubmit={save}>
      <div class="line">
        <span class="text-label">{t("pluginRouter.use")}</span>
        <Toggle checked={form.enabled} label={t("pluginRouter.use")} onchange={(on) => form && (form.enabled = on)} />
      </div>
      <ProviderSelect providers={deciding} value={form.provider} onchange={choose} />
      <ModelSelect label={t("pluginRouter.model")} {options} listedOnly bind:value={form.model} />
      {#if listing}<span class="text-caption">{listing}</span>{/if}
      <label class="line">
        <span class="text-label">{t("pluginRouter.threshold")}</span>
        <input type="range" min="0.05" max="0.95" step="0.05" bind:value={form.threshold} />
        <span class="value">{Math.round(form.threshold * 100)}%</span>
      </label>
      <span class="text-caption">{t("pluginRouter.hint")}</span>
      <div>
        <button class="btn btn--primary" type="submit" disabled={testing}>{t("model.saveAndTest")}</button>
      </div>
    </form>
  {/if}
  {#if message}<p class="text-meta">{message}</p>{/if}
</SettingsCard>

<style>
  .fields {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .line {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    flex-wrap: wrap;
  }
  input[type="range"] {
    flex: 1;
    min-width: 120px;
  }
  .value {
    min-width: 3ch;
    font-variant-numeric: tabular-nums;
  }
  p {
    margin: 0;
  }
</style>
