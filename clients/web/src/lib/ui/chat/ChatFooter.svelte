<script module lang="ts">
  /** The model: picked from a menu for the conversation `pick` names, or only named. */
  export type FooterModel = { pick: { threadId: string; running: boolean } } | { name: string; title: string };
  /** The Files button, which shows or hides the folder panel beside it. */
  export type FooterFolder = { open: boolean; title: string; ontoggle: () => void };
  /** How full the context is: `tokens` of `limit`, its card's `heading` and `note`. */
  export type FooterFuel = { tokens: number; limit: number; heading: string; note: string };
</script>

<script lang="ts">
  import FolderTreeIcon from "@lucide/svelte/icons/folder-tree";
  import type { Snippet } from "svelte";
  import type { Stats } from "$lib/conversationStats";
  import ConversationStats from "./ConversationStats.svelte";
  import FuelGauge from "./FuelGauge.svelte";
  import ModelPicker from "./ModelPicker.svelte";
  import StatusBar from "./StatusBar.svelte";
  import StatusEnd from "./StatusEnd.svelte";
  import { t } from "$lib/i18n.svelte";

  // The status line under a message box: the conversation's (ChatPanel) and a coding session's beside it
  // (TaskSessionView), laid out alike from what each gives. First what `children` holds (the conversation's work
  // elsewhere), then the stats (and how long it's been at it, a session's), the model (a picker where it can be
  // changed, its name otherwise) or, in its place, the agent the conversation is handed to (`agent`, given the Files
  // button to show beside its name), the Files button, and how full the context is at the right end. What isn't given
  // isn't shown: stats and the context while they load.

  type Props = {
    stats: Stats | null;
    elapsed?: string;
    model?: FooterModel | null;
    agent?: Snippet<[Snippet]>;
    folder?: FooterFolder | null;
    fuel: FooterFuel | null;
    children?: Snippet;
  };
  let { stats, elapsed = "", model = null, agent, folder = null, fuel, children }: Props = $props();
</script>

{#snippet files()}
  {#if folder}
    <button
      type="button"
      class="btn btn--ghost btn--sm folder-button"
      class:fixed={!agent}
      aria-pressed={folder.open}
      aria-label={t("handedFolder.title")}
      title={folder.title}
      onclick={folder.ontoggle}><FolderTreeIcon size={13} /><span class="folder-label">{t("handedFolder.title")}</span></button
    >
  {/if}
{/snippet}

<StatusBar>
  {@render children?.()}
  {#if stats}<ConversationStats {stats} {elapsed} />{/if}
  {#if agent}
    {@render agent(files)}
  {:else}
    {#if model && "pick" in model}
      <ModelPicker threadId={model.pick.threadId} running={model.pick.running} />
    {:else if model}
      <span class="model" title={model.title}>{model.name}</span>
    {/if}
    {@render files()}
  {/if}
  {#if fuel}
    <StatusEnd><FuelGauge tokens={fuel.tokens} limit={fuel.limit} heading={fuel.heading} note={fuel.note} /></StatusEnd>
  {/if}
</StatusBar>

<style>
  /* Only named, as ModelPicker's name. */
  .model {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    color: #e5b931;
    cursor: default;
  }
  /* Tight around its label, as the way back beside it: a small button's own padding left a wide gap between them. */
  .folder-button {
    padding: 4px 6px;
  }
  /* A control keeps its size; the status bar's other items give way. */
  .fixed {
    flex: none;
  }
  /* With little room in the status bar (StatusBar's container), the Files button is its icon alone. */
  @container status-bar (max-width: 640px) {
    .folder-label {
      display: none;
    }
    .folder-button {
      padding: 4px;
    }
  }
</style>
