<script lang="ts">
  import { resource } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import Part from "./Part.svelte";

  // The side panel's Context: what the assistant gets with every message of the conversation. Read again after each
  // reply and when its pinned skills change.
  let { threadId }: { threadId: string } = $props();

  const found = resource((c) => c.conversations.context(threadId), ["run_finished", "pinned_skills"]);
  const context = $derived(found.data);
  const loaded = $derived(context?.loaded ?? []);
  const pinned = $derived(context?.pinned ?? []);
</script>

<div class="context" role="region" aria-label={t("context.conversationTitle")}>
  <p class="text-meta">{t("context.conversationDescription")}</p>
  {#if found.error}
    <p class="error-text">{found.error}</p>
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
</div>

<style>
  .context {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    padding: 6px 0 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
    border-top: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
  }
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
