<script lang="ts">
  import Paperclip from "@lucide/svelte/icons/paperclip";
  import { resource } from "$lib/daemon.svelte";
  import { size, source, when } from "$lib/files";
  import { t } from "$lib/i18n.svelte";
  import EmptyState from "../../EmptyState.svelte";
  import FilePreview from "../../FilePreview.svelte";
  import FileThumb from "./FileThumb.svelte";

  // The side panel's Attachments: the files the user sent in the conversation and those its tools brought, newest first.
  // One opens under its row as the Files page shows it, to see or download.
  let { threadId }: { threadId: string } = $props();
  const found = resource((c) => c.files.ofConversation(threadId), ["conversations", "files", "run_finished"]);
  const files = $derived(found.data ?? []);
  let opened = $state<string | null>(null);
</script>

{#if found.error && !found.data}
  <p class="error-text">{found.error}</p>
{:else if files.length}
  <ul class="files">
    {#each files as file (file.path)}
      {@const open = file.path === opened}
      <li class:open>
        <button type="button" title={file.name} aria-expanded={open} onclick={() => (opened = open ? null : file.path)}>
          <FileThumb {file} />
          <span class="what">
            <span class="name">{file.name}</span>
            <span class="text-meta">{size(file.size)} · {when(file.uploaded_at)}</span>
            {#if file.tool}<span class="text-meta">{source(file)}</span>{/if}
          </span>
        </button>
        {#if open}<div class="preview"><FilePreview {file} /></div>{/if}
      </li>
    {/each}
  </ul>
{:else if found.data}
  <EmptyState icon={Paperclip} title={t("sidePanel.noAttachments")} text={t("sidePanel.noAttachmentsHint")} />
{/if}

<style>
  .files {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    list-style: none;
    margin: 0;
    padding: 6px 0 0;
    display: flex;
    flex-direction: column;
    gap: 2px;
    border-top: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
  }
  li {
    flex: none;
    border-radius: var(--radius-md);
  }
  li:hover,
  li.open {
    background: var(--color-bg-hover-ghost);
  }
  button {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 6px;
    border: 0;
    background: none;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .what {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }
  .what > span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .name {
    font-size: var(--font-size-sm);
    font-weight: 500;
  }
  .preview {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 2px 6px 8px;
  }
</style>
