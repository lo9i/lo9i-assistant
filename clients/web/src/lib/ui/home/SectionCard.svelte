<script lang="ts">
  import { resolve } from "$app/paths";
  import ExternalLink from "@lucide/svelte/icons/external-link";
  import Pencil from "@lucide/svelte/icons/pencil";
  import Trash from "@lucide/svelte/icons/trash-2";
  import type { Snippet } from "svelte";
  import type { HomeCard, PluginIcon as Icon } from "$lib/api/types";
  import "$lib/card";
  import { isWide, itemWhen, linked } from "$lib/home";
  import { t } from "$lib/i18n.svelte";
  import { pageHref } from "$lib/pages";
  import { pluginLabel } from "$lib/plugins";
  import PluginIcon from "../PluginIcon.svelte";

  // A section of Home in lo9i's card (<lo9i-card>, which its grid moves, resizes and collapses; docs/page-cards.md): what
  // it can do and what it shows.
  type Props = {
    card: HomeCard;
    // The icon of the plugin it reads first; none when that isn't installed.
    icon?: Icon | null;
    // YYYY-MM-DD, to say when each item is.
    today: string;
    refreshing: boolean;
    onedit: () => void;
    ondelete: () => void;
    /** What it shows instead of its result's items (the Conversations and Open loops cards, drawn live). */
    children?: Snippet;
  };
  let { card, icon = null, today, refreshing, onedit, ondelete, children }: Props = $props();
  const result = $derived(card.result);
  const items = $derived(result?.items ?? []);
  const timed = $derived(items.some((item) => itemWhen(item, today)));
</script>

<lo9i-card name={card.section.id} heading={card.section.title} columns={isWide(items) ? 2 : 1} full-screen>
  {#if icon}<span slot="icon" class="plugin-icon"><PluginIcon {icon} size={18} /></span>{/if}
  <button
    slot="actions"
    data-on-hover
    class="btn btn--icon"
    title={t("common.edit")}
    aria-label={t("home.editName", { title: card.section.title })}
    onclick={onedit}><Pencil size={16} /></button
  >
  <button
    slot="actions"
    data-on-hover
    class="btn btn--icon"
    title={t("common.remove")}
    aria-label={t("home.removeName", { title: card.section.title })}
    onclick={ondelete}><Trash size={16} /></button
  >
  {#if result?.page}
    <a
      slot="actions"
      class="btn btn--icon"
      href={resolve("/pages/[name]", { name: result.page })}
      title={t("home.openPage", { page: pluginLabel(result.page) })}
      aria-label={t("home.openPage", { page: pluginLabel(result.page) })}><ExternalLink size={16} /></a
    >
  {/if}

  {#if children}
    {@render children()}
  {:else if !result}
    <p class="text-meta">{refreshing ? t("home.building") : t("home.notBuilt")}</p>
  {:else if result.status === "unavailable"}
    <p class="text-meta">{result.error} <a href={resolve("/plugins")}>{t("home.openPlugins")}</a></p>
  {:else}
    {#if result.status === "failed"}
      <p class="error-text small">{t("home.couldntUpdate", { error: result.error })}</p>
    {/if}
    {#if items.length}
      <ul class:stale={result.status === "failed"} class:timed>
        {#each items as item, i (i)}
          {@const { subtitle, url } = linked(item)}
          <li>
            {#if timed}<span class="when">{itemWhen(item, today)}</span>{/if}
            <span class="what">
              {#if url}
                <a class="title" href={url} target="_blank" rel="noopener noreferrer">{item.title}</a>
              {:else if item.page_path && result.page}
                <!-- Its place on the plugin's page, in the app. -->
                <a class="title" href={pageHref(resolve("/pages/[name]", { name: result.page }), item.page_path)}>{item.title}</a>
              {:else}
                <span class="title">{item.title}</span>
              {/if}
              {#if subtitle}<span class="text-label">{subtitle}</span>{/if}
            </span>
          </li>
        {/each}
      </ul>
    {:else if result.status === "ok" && !result.note}
      <p class="text-meta">{t("home.nothing")}</p>
    {/if}
    {#if result.note}<p class="text-meta">{result.note}</p>{/if}
  {/if}
</lo9i-card>

<style>
  .plugin-icon {
    display: inline-flex;
  }
  .btn {
    --btn-icon-size: 28px;
  }
  /* Full screen there's room for the whole list. */
  :global(lo9i-card[maximized] ul) {
    max-height: none;
  }
  /* One column of times as wide as the longest ("Tomorrow 21:00"), so the titles line up; none when no item has
   a time. A long list scrolls past about five items, so its card doesn't tower over the others. */
  ul {
    list-style: none;
    margin: 0;
    padding: 0 4px 0 0;
    max-height: 18rem;
    overflow-y: auto;
    overscroll-behavior: contain;
    display: grid;
    grid-template-columns: 1fr;
    column-gap: 16px;
  }
  ul.timed {
    grid-template-columns: max-content 1fr;
  }
  ul.stale {
    opacity: 0.6;
  }
  li {
    display: grid;
    grid-column: 1 / -1;
    grid-template-columns: subgrid;
    padding: 8px 0;
    border-top: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
  }
  li:first-child {
    border-top: 0;
    padding-top: 0;
  }
  .when {
    white-space: nowrap;
    font-size: var(--font-size-sm);
    font-variant-numeric: tabular-nums;
    color: var(--color-text-muted);
  }
  .what {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .title {
    font-weight: 500;
  }
  a.title {
    align-self: flex-start;
    color: inherit;
    text-decoration: none;
  }
  a.title:hover,
  a.title:focus-visible {
    text-decoration: underline;
  }
  p {
    margin: 0;
  }
  .small {
    font-size: var(--font-size-sm);
  }
</style>
