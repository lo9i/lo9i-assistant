<script lang="ts">
  import Paperclip from "@lucide/svelte/icons/paperclip";
  import { resource } from "$lib/daemon.svelte";
  import { size, source, when } from "$lib/files";
  import { t } from "$lib/i18n.svelte";
  import EmptyState from "../../EmptyState.svelte";
  import FilePreview from "../../FilePreview.svelte";
  import PanelCard from "../PanelCard.svelte";
  import PanelCards from "../PanelCards.svelte";
  import FileThumb from "./FileThumb.svelte";

  // The side panel's Attachments: the files the user sent in the conversation and those its tools brought, newest first,
  // a card each. One opens under its card as the Files page shows it, to see or download.
  let { threadId }: { threadId: string } = $props();
  const found = resource((c) => c.files.ofConversation(threadId), ["conversations", "files", "run_finished"]);
  const files = $derived(found.data ?? []);
  let opened = $state<string | null>(null);
</script>

{#if found.error && !found.data}
  <p class="error-text">{found.error}</p>
{:else if files.length}
  <PanelCards>
    {#each files as file (file.path)}
      {@const open = file.path === opened}
      {@const tool = file.tool ? source(file) : ""}
      <PanelCard
        title={file.name}
        hint={[file.name, tool].filter(Boolean).join("\n")}
        expanded={open}
        line={tool}
        onopen={() => (opened = open ? null : file.path)}
      >
        {#snippet lead()}<FileThumb {file} />{/snippet}
        {#snippet meta()}{size(file.size)} · {when(file.uploaded_at)}{/snippet}
        {#if open}<div class="preview"><FilePreview {file} /></div>{/if}
      </PanelCard>
    {/each}
  </PanelCards>
{:else if found.data}
  <EmptyState icon={Paperclip} title={t("sidePanel.noAttachments")} text={t("sidePanel.noAttachmentsHint")} />
{/if}

<style>
  .preview {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 8px 6px;
  }
</style>
