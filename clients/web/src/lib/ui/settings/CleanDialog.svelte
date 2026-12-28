<script lang="ts">
  import { resource } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { categoryName, cleanGroups, cleans, diskSize, shownPath } from "$lib/disk";
  import type { DiskCategory } from "$lib/api/types";
  import Modal from "../Modal.svelte";

  // What cleaning one category, or every one (null), deletes, as the daemon's own plan lists it, before the user
  // confirms it. The answer carries the paths listed, so nothing that came up since goes with them; null cancels.
  type Props = { category: DiskCategory | null; home: string; onanswer: (paths: string[] | null) => void };
  let { category, home, onanswer }: Props = $props();
  const plan = resource((c) => c.disk.plan(category ? [category.name] : []), []);
  const items = $derived(plan.data?.items ?? []);
  const groups = $derived(cleanGroups(items));
  const size = $derived(plan.data ? diskSize(items.reduce((sum, i) => sum + i.bytes, 0)) : "…");
  const title = $derived(category ? t("disk.cleanTitle", { size, name: categoryName(category.name) }) : t("disk.cleanUpTitle", { size }));
  const about = $derived.by(() => {
    if (!category) return t("disk.cleanUpText");
    return category.on_request ? t("disk.downloadsText", { size }) : `${cleans(category.name)}.`;
  });
</script>

<Modal {title} width={440} onclose={() => onanswer(null)}>
  {#if plan.data === undefined}
    <p class="text-meta">{plan.error ?? t("disk.looking")}</p>
  {:else}
    <p class="text-label">{about}</p>
    {#each plan.data.waiting as waiting (waiting.path)}
      <p class="text-meta">{waiting.reason}</p>
    {/each}
    {#each groups as group (group.category)}
      <section>
        <h3><span>{categoryName(group.category)}</span><span class="size">{diskSize(group.bytes)}</span></h3>
        {#if group.category === "database"}
          <p class="text-meta">{t("disk.compacted", { size: diskSize(group.bytes) })}</p>
        {:else}
          <ul>
            {#each group.items as item (item.path)}
              <li><span class="path">{shownPath(item.path, home)}</span><span class="size">{diskSize(item.bytes)}</span></li>
            {/each}
          </ul>
        {/if}
      </section>
    {:else}
      <p class="text-meta">{t("disk.nothingToClean")}</p>
    {/each}
  {/if}
  {#snippet footer()}
    <!-- svelte-ignore a11y_autofocus -->
    <button class="btn btn--ghost" onclick={() => onanswer(null)} autofocus>{t("common.cancel")}</button>
    <button class="btn btn--danger" disabled={!items.length} onclick={() => onanswer(items.map((i) => i.path))}>{t("disk.delete")}</button>
  {/snippet}
</Modal>

<style>
  h3,
  li {
    display: flex;
    justify-content: space-between;
    gap: 12px;
  }
  h3 {
    margin: 0 0 4px;
    font-size: var(--font-size-sm);
    font-weight: 600;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    font-size: var(--font-size-xs);
  }
  li {
    padding: 2px 0;
    color: var(--color-text-muted);
  }
  .path {
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .size {
    flex: none;
    font-variant-numeric: tabular-nums;
  }
</style>
