<script lang="ts">
  import type { ModelProvider } from "$lib/api/types";
  import { t } from "$lib/i18n.svelte";

  // The provider of a model picked in Settings → Model.
  let { providers, value, onchange }: { providers: ModelProvider[]; value: string; onchange: (id: string) => void } = $props();
</script>

<label class="picker">
  <span class="text-label">{t("model.provider")}</span>
  <select class="input" {value} aria-label={t("model.provider")} onchange={(e) => onchange(e.currentTarget.value)}>
    {#each providers as p (p.id)}
      <option value={p.id}>{p.name}</option>
    {/each}
  </select>
</label>

<style>
  .picker {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
</style>
