<script lang="ts">
  import type { Handoff } from "$lib/api/types";
  import type { Card } from "$lib/chat/backgroundWork";
  import { t } from "$lib/i18n.svelte";
  import type { SideTab } from "$lib/sidePanel.svelte";
  import BackgroundCards from "./background/BackgroundCards.svelte";
  import HandedFolder from "./folder/HandedFolder.svelte";
  import SidePanel from "./SidePanel.svelte";

  // The one panel at the right of a conversation: what it has in the background (Tasks) and its files (Files: the folder
  // of the agent it's handed to, else the home folder), a tab each; with nothing in the background, only the files.
  type Props = {
    threadId: string;
    cards: Card[];
    /** The card whose detail shows beside the chat. */
    shown: string | null;
    handoff: Handoff | null;
    tab: SideTab;
    ontab: (tab: SideTab) => void;
    onopen: (card: Card) => void;
    onremoved: (card: Card) => void;
    onclose: () => void;
  };
  let { threadId, cards, shown, handoff, tab, ontab, onopen, onremoved, onclose }: Props = $props();
  // The file open in Files, which needs more room than a list: each keeps the width it was dragged to.
  let picked = $state<string | null>(null);
  const wide = $derived(tab === "files" && picked !== null);
  // Read the first time they show, then kept while the panel is open, so going to Tasks and back loses no place.
  let filesRead = $state(false);
  $effect(() => {
    if (tab === "files") filesRead = true;
  });
</script>

<SidePanel
  name={wide ? "folder.file" : tab === "tasks" ? "side.tasks" : "folder"}
  label={cards.length ? t("sidePanel.title") : t("handedFolder.title")}
  hideLabel={t("sidePanel.hide")}
  {wide}
  {onclose}
>
  {#snippet header()}
    {#if cards.length}
      <div class="tabs" role="tablist" aria-label={t("sidePanel.title")}>
        <button type="button" role="tab" aria-selected={tab === "tasks"} class:active={tab === "tasks"} onclick={() => ontab("tasks")}
          >{t("sidePanel.tasks")}</button
        >
        <button type="button" role="tab" aria-selected={tab === "files"} class:active={tab === "files"} onclick={() => ontab("files")}
          >{t("handedFolder.title")}</button
        >
      </div>
    {:else}
      <span class="title">{t("handedFolder.title")}</span>
    {/if}
  {/snippet}
  {#if tab === "tasks"}<BackgroundCards {threadId} {cards} {shown} {onopen} {onremoved} />{/if}
  {#if tab === "files" || filesRead}<HandedFolder {threadId} {handoff} bind:picked hidden={tab !== "files"} />{/if}
</SidePanel>

<style>
  .title {
    padding-left: 4px;
    font-weight: 600;
    color: var(--color-text-primary);
  }
</style>
