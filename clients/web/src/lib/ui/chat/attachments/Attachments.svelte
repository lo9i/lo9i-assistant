<script lang="ts">
  import Paperclip from "@lucide/svelte/icons/paperclip";
  import { resource } from "$lib/daemon.svelte";
  import { attachmentTab, type AttachmentTab } from "$lib/chat/detailTabs.svelte";
  import { size, source, when } from "$lib/files";
  import { t } from "$lib/i18n.svelte";
  import EmptyState from "../../EmptyState.svelte";
  import PanelCard from "../PanelCard.svelte";
  import PanelCards from "../PanelCards.svelte";
  import FileThumb from "./FileThumb.svelte";

  // The side panel's Attachments: the files the user sent in the conversation and those its tools brought, newest first,
  // a card each, which opens it as a tab in the chat's place (ui/chat/FileTabs.svelte).
  type Props = {
    threadId: string;
    /** The tab shown there. */
    current: string | null;
    onopen: (file: AttachmentTab) => void;
  };
  let { threadId, current, onopen }: Props = $props();
  const found = resource((c) => c.files.ofConversation(threadId), ["conversations", "files", "run_finished"]);
  const files = $derived(found.data ?? []);
</script>

{#if found.error && !found.data}
  <p class="error-text">{found.error}</p>
{:else if files.length}
  <PanelCards>
    {#each files as file (file.path)}
      {@const tab = attachmentTab(file)}
      {@const tool = file.tool ? source(file) : ""}
      <PanelCard
        title={file.name}
        hint={[file.name, tool].filter(Boolean).join("\n")}
        current={tab.key === current}
        line={tool}
        onopen={() => onopen(tab)}
      >
        {#snippet lead()}<FileThumb {file} />{/snippet}
        {#snippet meta()}{size(file.size)} · {when(file.uploaded_at)}{/snippet}
      </PanelCard>
    {/each}
  </PanelCards>
{:else if found.data}
  <EmptyState icon={Paperclip} title={t("sidePanel.noAttachments")} text={t("sidePanel.noAttachmentsHint")} />
{/if}
