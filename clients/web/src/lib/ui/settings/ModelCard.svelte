<script lang="ts">
  import { untrack } from "svelte";
  import type { ModelChange, ModelOption, ModelProvider } from "$lib/api/types";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import SettingsCard from "../Card.svelte";
  import SecretInput from "../SecretInput.svelte";
  import ModelSelect from "./ModelSelect.svelte";
  import ProviderSelect from "./ProviderSelect.svelte";
  import { showsOnAsk } from "$lib/settingsShown";

  const { client } = useDaemon();
  const loaded = resource((c) => c.model.status(), ["settings"]);
  const providers = resource((c) => c.model.providers(), ["settings"]);
  const s = $derived(loaded.data);
  let form = $state<ModelChange>({ provider: "", values: {}, model: "", worker_model: "" });
  let message = $state("");
  let testing = $state(false);
  const provider = $derived<ModelProvider | undefined>(providers.data?.find((p) => p.id === form.provider));
  const current = $derived(s !== undefined && form.provider === s.provider);
  // The provider's models for the key typed or saved, to pick from (Copilot, OpenRouter and Ollama list them); empty
  // otherwise, and the model ids are typed.
  let options = $state<ModelOption[]>([]);
  let listing = $state("");

  // The form starts from what's in use, and follows it when it changes elsewhere.
  $effect(() => {
    if (s) form = { provider: s.provider, values: { ...s.values }, model: s.model, worker_model: s.worker_model };
  });

  /** A provider's suggested models, or the ones in use when it's the current provider. */
  function choose(id: string): void {
    const p = providers.data?.find((x) => x.id === id);
    const inUse = s !== undefined && id === s.provider;
    form = {
      provider: id,
      values: inUse ? { ...(s?.values ?? {}) } : {},
      model: inUse ? (s?.model ?? "") : (p?.model ?? ""),
      worker_model: inUse ? (s?.worker_model ?? "") : (p?.worker_model ?? ""),
    };
  }

  async function loadModels(): Promise<void> {
    if (!form.provider) return;
    try {
      options = await client.model.available(form.provider, form.values);
      listing = "";
    } catch (e) {
      options = [];
      listing = describe(e);
    }
  }

  // Again whenever the provider changes; after a key or an address is typed, when it's left.
  $effect(() => {
    void form.provider;
    untrack(loadModels);
  });

  /** Saved secrets are never sent back: an empty field keeps them. */
  function placeholder(key: string, label: string, required: boolean): string {
    if (current && s?.secrets_set.includes(key)) return t("model.savedSecret");
    return required ? label : t("model.optional", { label });
  }

  async function save(): Promise<void> {
    testing = true;
    message = provider && !provider.installed ? t("model.installing", { package: provider.package }) : t("model.testing");
    try {
      await client.model.set(form);
      message = t("model.saved");
      providers.reload();
    } catch (e) {
      message = describe(e);
    } finally {
      testing = false;
    }
    loaded.reload();
  }

  function providerName(id: string): string {
    return providers.data?.find((p) => p.id === id)?.name ?? id;
  }

  showsOnAsk(
    () =>
      loaded.data && `Model: provider ${loaded.data.provider}, main model ${loaded.data.model}, worker model ${loaded.data.worker_model}`,
  );
</script>

<SettingsCard id="model" columns="half" title={t("model.title")} sub={t("model.sub")}>
  {#snippet status()}
    {#if s}
      <span class="pill" class:pill--accent={s.source === "app"}
        >{providerName(s.provider)} · {s.source === "app" ? t("model.setHere") : t("model.fromEnv")}</span
      >
    {/if}
  {/snippet}
  {#if s === undefined}
    <p class="text-meta">{loaded.error ?? t("common.loading")}</p>
  {:else}
    <form
      class="fields"
      onsubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <ProviderSelect providers={providers.data ?? []} value={form.provider} onchange={choose} />
      {#if provider}
        {#if provider.help}<span class="text-caption">{provider.help}</span>{/if}
        {#each provider.fields as f (f.key)}
          <label class="fields">
            <span class="text-label">{f.label}</span>
            {#if f.options?.length}
              <select
                class="input"
                aria-label={f.label}
                bind:value={() => form.values[f.key] || f.options[0], (v) => (form.values[f.key] = v)}
              >
                {#each f.options as o (o)}<option value={o}>{o}</option>{/each}
              </select>
            {:else if f.secret}
              <SecretInput
                label={f.label}
                placeholder={placeholder(f.key, f.label, f.required)}
                bind:value={form.values[f.key]}
                onchange={loadModels}
              />
            {:else}
              <input
                class="input"
                autocomplete="off"
                placeholder={placeholder(f.key, f.label, f.required)}
                aria-label={f.label}
                bind:value={form.values[f.key]}
                onchange={loadModels}
              />
            {/if}
            {#if f.help}<span class="text-caption">{f.help}</span>{/if}
          </label>
        {/each}
        {#if !provider.installed}
          <span class="text-caption">{t("model.installsBefore")} <code>{provider.package}</code> {t("model.installsAfter")}</span>
        {/if}
      {/if}
      <div class="row">
        <ModelSelect label={t("model.main")} {options} bind:value={form.model} />
        <ModelSelect label={t("model.worker")} hint={t("model.workerHint")} {options} bind:value={form.worker_model} />
      </div>
      {#if options.length}
        <span class="text-caption">{t("model.available", { count: options.length })}</span>
      {:else if listing}
        <span class="text-caption">{t("model.listFailed", { error: listing })}</span>
      {/if}
      <div class="row">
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
  .row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  p {
    margin: 0;
  }
</style>
