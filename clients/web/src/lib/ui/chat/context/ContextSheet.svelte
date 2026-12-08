<script lang="ts">
  import type { ConversationContext } from "$lib/api/types";
  import { describe } from "$lib/notices";
  import { t } from "$lib/i18n.svelte";
  import Part from "./Part.svelte";
  import SideSheet from "./SideSheet.svelte";

  type Props = {
    load: () => Promise<ConversationContext>;
    onclose: () => void;
  };
  let { load, onclose }: Props = $props();

  let context = $state<ConversationContext | null>(null);
  let problem = $state("");
  const loaded = $derived(context?.loaded ?? []);
  const pinned = $derived(context?.pinned ?? []);
  $effect(() => {
    load().then(
      (found) => (context = found),
      (e: unknown) => (problem = describe(e)),
    );
  });
</script>

<SideSheet title={t("context.conversationTitle")} description={t("context.conversationDescription")} {onclose}>
  {#if problem}
    <p class="error-text">{problem}</p>
  {:else if context}
    {#if !context.current}<p class="stale text-meta">{t("context.stale")}</p>{/if}
    {#if pinned.length}
      <Part label={t("context.pinned")} meta={pinned.join(", ")} text={pinned.join("\n")} />
    {/if}
    <Part label={t("context.loaded")} meta={loaded.length ? String(loaded.length) : t("context.noneLoaded")}>
      {#if loaded.length}
        <ul>
          {#each loaded as plugin (plugin.name)}
            <li><strong>{plugin.name}</strong> <span class="text-meta">{plugin.tools.join(", ")}</span></li>
          {/each}
        </ul>
      {:else}
        <p class="text-meta">{t("context.loadedHint")}</p>
      {/if}
    </Part>
    <h3 class="micro-label">{t("context.systemPrompt")}</h3>
    {#each context.sections as section, i (i)}
      <Part label={section.name} meta={t("context.lines", { count: section.text.split("\n").length })} text={section.text} />
    {/each}
    <Part label={t("context.raw")} text={context.system_prompt} />
  {:else}
    <p class="text-meta">{t("common.loading")}</p>
  {/if}
</SideSheet>

<style>
  h3 {
    margin: 8px 2px 0;
  }
  .stale {
    margin: 0 2px 4px;
    color: var(--color-warn);
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: var(--font-size-sm);
  }
  p {
    margin: 0;
  }
</style>
