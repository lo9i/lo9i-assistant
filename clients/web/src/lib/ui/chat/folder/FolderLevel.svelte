<script lang="ts">
  import Check from "@lucide/svelte/icons/check";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import Copy from "@lucide/svelte/icons/copy";
  import FileIcon from "@lucide/svelte/icons/file";
  import Folder from "@lucide/svelte/icons/folder";
  import FolderOpen from "@lucide/svelte/icons/folder-open";
  import type { FolderEntry } from "$lib/api/types";
  import type { ChangeMarks } from "$lib/chat/folderChanges";
  import type { Listing } from "$lib/chat/folderTree.svelte";
  import { t } from "$lib/i18n.svelte";
  import ChangeMark from "./ChangeMark.svelte";
  import Self from "./FolderLevel.svelte";

  // One folder of the handed folder's tree, and the folders open inside it, each a level deeper. A folder opens on a
  // click, listed the first time; a file opens its preview. What git says was deleted shows where it was, struck
  // through: a deleted file opens on what it had, a deleted folder on the files deleted with it. A folder picker
  // (FolderPicker.svelte) shows only some entries (`shows`: folders, not hidden ones) and picks folders too
  // (`pickFolders`: a click opens or closes one and picks it). Given `oncopy`, each entry has a button that copies its
  // full path, marked done while `copied` is that path. Given `cursor` (null for none yet), the panel moves through the
  // rows from the keyboard (lib/chat/treeKeys.ts): only the cursor's row is in the tab order, the first one before any.
  type Props = {
    path: string;
    listings: Record<string, Listing>;
    opened: Record<string, boolean>;
    marks: ChangeMarks;
    picked: string | null;
    ontoggle: (path: string) => void;
    onpick: (path: string) => void;
    depth?: number;
    shows?: (entry: FolderEntry) => boolean;
    pickFolders?: boolean;
    oncopy?: (path: string) => void;
    copied?: string | null;
    cursor?: string | null;
  };
  let {
    path,
    listings,
    opened,
    marks,
    picked,
    ontoggle,
    onpick,
    depth = 0,
    shows,
    pickFolders = false,
    oncopy,
    copied = null,
    cursor,
  }: Props = $props();
  const listing = $derived(listings[path]);
  const entries = $derived(listing && "contents" in listing ? listing.contents.entries.filter((e) => !shows || shows(e)) : []);

  /** In the tab order: the cursor's row, or the first row while there's no cursor; every row without a cursor kept. */
  function tabIndex(entry: FolderEntry, index: number): number | undefined {
    if (cursor === undefined) return undefined;
    return entry.path === cursor || (cursor === null && depth === 0 && index === 0) ? 0 : -1;
  }

  function clicked(entry: FolderEntry): void {
    if (!entry.folder) return onpick(entry.path);
    ontoggle(entry.path);
    if (pickFolders) onpick(entry.path);
  }
</script>

{#if !listing}
  <p class="note text-caption" style:--depth={depth}>{t("common.loading")}</p>
{:else if "error" in listing}
  <p class="note error-text" style:--depth={depth}>{listing.error}</p>
{:else if !entries.length}
  <p class="note text-caption" style:--depth={depth}>{t("handedFolder.empty")}</p>
{:else}
  <ul role={depth ? "group" : "tree"} aria-label={depth ? undefined : t("handedFolder.title")}>
    {#each entries as entry, index (entry.path)}
      {@const mark = marks.of(entry.path, entry.folder)}
      {@const open = !!opened[entry.path]}
      <li role="treeitem" aria-expanded={entry.folder ? open : undefined} aria-selected={entry.path === picked}>
        <div class="line">
          <button
            class="row"
            class:picked={entry.path === picked}
            class:gone={entry.deleted}
            class:cursor={cursor !== undefined && entry.path === cursor}
            data-path={entry.path}
            tabindex={tabIndex(entry, index)}
            style:--depth={depth}
            title={entry.path}
            onclick={() => clicked(entry)}
          >
            {#if entry.folder}
              <span class="chevron" class:open><ChevronRight size={12} /></span>
              {#if open}<FolderOpen size={14} />{:else}<Folder size={14} />{/if}
            {:else}
              <span class="chevron"></span><FileIcon size={14} />
            {/if}
            <span class="name">{entry.name}</span>
            {#if mark}<ChangeMark {mark} />{/if}
          </button>
          {#if oncopy}
            {@const done = copied === entry.path}
            {@const label = done ? t("handedFolder.copiedPath") : t("handedFolder.copyPath")}
            <button class="btn btn--ghost btn--icon copy" class:done title={label} aria-label={label} onclick={() => oncopy(entry.path)}
              >{#if done}<Check size={12} />{:else}<Copy size={12} />{/if}</button
            >
          {/if}
        </div>
        {#if entry.folder && open}
          <Self
            path={entry.path}
            {listings}
            {opened}
            {marks}
            {picked}
            {ontoggle}
            {onpick}
            depth={depth + 1}
            {shows}
            {pickFolders}
            {oncopy}
            {copied}
            {cursor}
          />
        {/if}
      </li>
    {/each}
  </ul>
  {#if listing.contents.truncated}<p class="note text-caption" style:--depth={depth}>{t("handedFolder.moreEntries")}</p>{/if}
{/if}

<style>
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .line {
    display: flex;
    align-items: center;
    border-radius: var(--radius-sm);
  }
  .line:hover {
    background: var(--color-bg-hover-ghost);
  }
  /* Shown on the entry pointed at or focused, and always where nothing points (a touch screen). */
  .copy {
    --btn-icon-size: 22px;
    flex: none;
    margin-right: 4px;
    opacity: 0;
  }
  .line:hover .copy,
  .line:focus-within .copy,
  .copy.done {
    opacity: 1;
  }
  .copy.done {
    color: var(--color-accent);
  }
  @media (hover: none) {
    .copy {
      opacity: 1;
    }
  }
  .row {
    flex: 1;
    min-width: 0;
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 3px 8px 3px calc(8px + var(--depth) * 14px);
    border: 0;
    border-radius: var(--radius-sm);
    background: none;
    color: var(--color-text-muted);
    font: inherit;
    font-size: var(--font-size-sm);
    text-align: left;
    cursor: pointer;
  }
  .row:hover {
    color: var(--color-text-primary);
  }
  .row:focus-visible,
  .row.cursor:focus {
    outline: 2px solid color-mix(in srgb, var(--color-accent) 70%, transparent);
    outline-offset: -2px;
  }
  .row.gone .name {
    text-decoration: line-through;
    opacity: 0.7;
  }
  .row.picked {
    background: color-mix(in srgb, var(--color-text-primary) 8%, transparent);
    color: var(--color-text-primary);
    box-shadow: inset 3px 0 0 var(--color-accent);
  }
  .chevron {
    display: inline-flex;
    flex: none;
    width: 12px;
    transition: transform 0.12s ease;
  }
  .chevron.open {
    transform: rotate(90deg);
  }
  .name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .note {
    margin: 0;
    padding: 3px 8px 3px calc(26px + var(--depth) * 14px);
  }
</style>
