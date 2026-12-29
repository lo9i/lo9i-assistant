<script lang="ts">
  import FolderTree from "@lucide/svelte/icons/folder-tree";
  import Layers from "@lucide/svelte/icons/layers";
  import Paperclip from "@lucide/svelte/icons/paperclip";
  import ScrollText from "@lucide/svelte/icons/scroll-text";
  import Bot from "@lucide/svelte/icons/bot";
  import type { Handoff } from "$lib/api/types";
  import { agentsStatus, byAgent, working, type Card } from "$lib/chat/backgroundWork";
  import type { OpenFile } from "$lib/chat/detailTabs.svelte";
  import { t } from "$lib/i18n.svelte";
  import type { SideTab } from "$lib/sidePanel.svelte";
  import { sidePanel } from "$lib/sidebar.svelte";
  import { tooltip } from "$lib/tooltip";
  import EmptyState from "../EmptyState.svelte";
  import Attachments from "./attachments/Attachments.svelte";
  import BackgroundCards from "./background/BackgroundCards.svelte";
  import ConversationContext from "./context/ConversationContext.svelte";
  import HandedFolder from "./folder/HandedFolder.svelte";
  import SidePanel from "./SidePanel.svelte";

  // The one panel at the right of a conversation: its coding agents' work (Agents), what else it has in
  // the background (Tasks: subagents, scheduled checks, plugins' downloads), its files (Files: the folder
  // of the agent it's handed to, else the home folder), the files sent and brought there (Attachments) and what the assistant gets with every message there (Context), a
  // tab each. It always shows; the user collapses it to a strip, as the sidebar, with each tab's icon, which opens it there.
  // Agents' icon pulses while one works, whichever tab shows; its tooltip says how they're doing.
  type Props = {
    threadId: string;
    cards: Card[];
    /** The cards aren't read yet, so none doesn't mean there are none. */
    loading?: boolean;
    /** The tab shown in the chat's place: a card's detail or a file. */
    shown: string | null;
    handoff: Handoff | null;
    tab: SideTab;
    ontab: (tab: SideTab) => void;
    onopen: (card: Card) => void;
    /** A file picked in Files or Attachments. */
    onfile: (file: OpenFile) => void;
    /** Refresh was pressed in Files. */
    onrefresh?: () => void;
    onremoved: (card: Card) => void;
    /** Without room beside the chat: above it. */
    stacked?: boolean;
  };
  let {
    threadId,
    cards,
    loading = false,
    shown,
    handoff,
    tab,
    ontab,
    onopen,
    onfile,
    onrefresh,
    onremoved,
    stacked = false,
  }: Props = $props();
  let files = $state<HandedFolder>();
  const filesShown = $derived(!sidePanel.collapsed && tab === "files");
  const attachmentsShown = $derived(!sidePanel.collapsed && tab === "attachments");
  const contextShown = $derived(!sidePanel.collapsed && tab === "context");
  // Read the first time they show, then kept, so going to Tasks, or collapsing the panel, and back loses no place.
  let filesRead = $state(false);
  $effect(() => {
    if (filesShown) filesRead = true;
  });
  const agents = $derived(cards.filter(byAgent));
  const tasks = $derived(cards.filter((card) => !byAgent(card)));
  // The cards of the tab shown, null in one without.
  const listed = $derived(sidePanel.collapsed ? null : tab === "agents" ? agents : tab === "tasks" ? tasks : null);

  type Tab = { id: SideTab; label: string; icon: typeof Layers; running?: number; pulsing?: boolean };
  const status = $derived(agentsStatus(agents));
  const agentsLabel = $derived(t("sidePanel.agents") + (status ? ` · ${t(`subagents.status.${status}`)}` : ""));
  const tabs = $derived<Tab[]>([
    {
      id: "agents",
      label: agentsLabel,
      icon: Bot,
      running: agents.filter(working).length,
      pulsing: agents.some((c) => c.status === "running"),
    },
    { id: "tasks", label: t("sidePanel.tasks"), icon: Layers, running: tasks.filter(working).length },
    { id: "files", label: t("handedFolder.title"), icon: FolderTree },
    { id: "attachments", label: t("sidePanel.attachments"), icon: Paperclip },
    { id: "context", label: t("context.button"), icon: ScrollText },
  ]);

  /** The folder shown in Files read again, after a file of it was saved or deleted. */
  export function refreshFiles(): void {
    void files?.refreshTree();
  }

  function expand(on: SideTab): void {
    ontab(on);
    sidePanel.toggle();
  }
</script>

{#snippet mark({ icon: Icon, running, pulsing }: Tab)}
  <Icon size={16} class={pulsing ? "pulsing" : undefined} />
  {#if running}<span class="count" aria-label={t("nav.workingCount", { count: running })}>{running}</span>{/if}
{/snippet}

<SidePanel name="side" label={t("sidePanel.title")} {stacked} collapsed={sidePanel.collapsed} oncollapse={() => sidePanel.toggle()}>
  {#snippet header()}
    <div class="icons" role="tablist" aria-label={t("sidePanel.title")}>
      {#each tabs as entry (entry.id)}
        {@const { id, label } = entry}
        <button
          type="button"
          role="tab"
          class="icon"
          aria-selected={tab === id}
          class:active={tab === id}
          aria-label={label}
          onclick={() => ontab(id)}
          {@attach tooltip(label, "below")}
        >
          {@render mark(entry)}
        </button>
      {/each}
    </div>
  {/snippet}
  {#snippet rail()}
    {#each tabs as entry (entry.id)}
      {@const { id, label } = entry}
      <button type="button" class="icon" aria-label={label} onclick={() => expand(id)} {@attach tooltip(label, stacked ? "below" : "left")}>
        {@render mark(entry)}
      </button>
    {/each}
  {/snippet}
  {#if listed?.length}
    <BackgroundCards {threadId} cards={listed} {shown} {onopen} {onremoved} />
  {:else if listed && !loading}
    {#if tab === "agents"}
      <EmptyState icon={Bot} title={t("sidePanel.noAgents")} text={t("sidePanel.noAgentsHint")} />
    {:else}
      <EmptyState icon={Layers} title={t("sidePanel.noTasks")} text={t("sidePanel.noTasksHint")} />
    {/if}
  {/if}
  {#if filesShown || filesRead}<HandedFolder
      bind:this={files}
      {threadId}
      {handoff}
      current={shown}
      onopen={onfile}
      {onrefresh}
      hidden={!filesShown}
    />{/if}
  {#if attachmentsShown}<Attachments {threadId} current={shown} onopen={onfile} />{/if}
  {#if contextShown}<ConversationContext {threadId} />{/if}
</SidePanel>

<style>
  .icons {
    display: flex;
    gap: 8px;
  }
  /* A tab's icon, straight on the panel, in its tab bar and in the strip: as the sidebar's while it's collapsed, its
     counts included. */
  .icon {
    position: relative;
    display: grid;
    place-items: center;
    flex: none;
    width: 28px;
    height: 28px;
    padding: 0;
    border: 0;
    border-radius: var(--radius-md);
    background: none;
    color: var(--color-text-muted);
    cursor: pointer;
    transition:
      background 0.12s ease,
      color 0.12s ease;
  }
  .icon:hover {
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-primary);
  }
  .icon:focus-visible {
    outline: 1px solid color-mix(in srgb, var(--color-text-primary) 40%, transparent);
    outline-offset: -1px;
  }
  /* The tab shown: its icon at full strength over a thin line, no box around it. */
  .icon.active {
    color: var(--color-text-primary);
  }
  .icon.active::after {
    content: "";
    position: absolute;
    bottom: -3px;
    left: 5px;
    right: 5px;
    height: 2px;
    border-radius: var(--radius-full);
    background: var(--glow);
  }
  /* An agent works: its icon goes between the theme's colours, as a slow heartbeat. */
  .icon :global(svg.pulsing) {
    color: var(--working-from);
    animation: pulse 1.8s ease-in-out infinite;
  }
  @keyframes pulse {
    0%,
    100% {
      color: var(--working-from);
      filter: drop-shadow(0 0 2px color-mix(in srgb, var(--working-from) 50%, transparent));
    }
    50% {
      color: var(--working-to);
      filter: drop-shadow(0 0 4px var(--working-to)) drop-shadow(0 0 8px color-mix(in srgb, var(--working-to) 60%, transparent));
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .icon :global(svg.pulsing) {
      animation: none;
    }
  }
  .count {
    position: absolute;
    top: -1px;
    left: 15px;
    min-width: 14px;
    height: 14px;
    padding: 0 3px;
    border-radius: var(--radius-full);
    background: var(--glow);
    color: #0b0d12;
    font-size: 9px;
    font-weight: 700;
    line-height: 14px;
    text-align: center;
  }
</style>
