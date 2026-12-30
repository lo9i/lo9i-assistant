<script lang="ts">
  import type { ModelOption } from "$lib/api/types";
  import { t } from "$lib/i18n.svelte";

  // A model picked in Settings → Model: a dropdown of those its provider lists, or the model id typed when it lists
  // none, unless it can only be a listed one (`listedOnly`).
  type Props = { label: string; hint?: string; options: ModelOption[]; value: string; listedOnly?: boolean };
  let { label, hint = label, options, value = $bindable(), listedOnly = false }: Props = $props();

  // Sorted by name; a model in use that the provider no longer lists stays offered, so it shows.
  const choices = $derived.by(() => {
    const listed = !value || options.some((m) => m.id === value);
    const known = listed ? [] : [{ id: value, name: t("model.notListed", { model: value }) }];
    return [...options, ...known].sort((a, b) => a.name.localeCompare(b.name));
  });
</script>

<label class="picker">
  <span class="text-label">{hint}</span>
  {#if options.length || listedOnly}
    <select class="input" aria-label={label} disabled={!choices.length} bind:value>
      {#each choices as m (m.id)}<option value={m.id}>{m.name}</option>{/each}
    </select>
  {:else}
    <input class="input" aria-label={label} bind:value />
  {/if}
</label>

<style>
  .picker {
    display: flex;
    flex-direction: column;
    gap: 8px;
    flex: 1;
    min-width: 200px;
  }
</style>
