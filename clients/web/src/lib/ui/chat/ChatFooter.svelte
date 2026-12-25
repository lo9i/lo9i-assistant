<script module lang="ts">
  /** The model: picked from a menu for the conversation `pick` names, or only named. */
  export type FooterModel = { pick: { threadId: string; running: boolean } } | { name: string; title: string };
  /** How full the context is: `tokens` of `limit`, its card's `heading` and `note`. */
  export type FooterFuel = { tokens: number; limit: number; heading: string; note: string };
</script>

<script lang="ts">
  import type { Snippet } from "svelte";
  import type { Stats } from "$lib/conversationStats";
  import ConversationStats from "./ConversationStats.svelte";
  import FuelGauge from "./FuelGauge.svelte";
  import ModelPicker from "./ModelPicker.svelte";
  import StatusBar from "./StatusBar.svelte";
  import StatusEnd from "./StatusEnd.svelte";

  // The status line under a message box: the conversation's (ChatPanel) and a coding session's beside it
  // (TaskSessionView), laid out alike from what each gives. First what `children` holds (the conversation's work
  // elsewhere), then the stats (and how long it's been at it, a session's), the model (a picker where it can be
  // changed, its name otherwise) or, in its place, the agent the conversation is handed to (`agent`), and how full the
  // context is at the right end. What isn't given isn't shown: stats and the context while they load.
  type Props = {
    stats: Stats | null;
    elapsed?: string;
    model?: FooterModel | null;
    agent?: Snippet;
    fuel: FooterFuel | null;
    children?: Snippet;
  };
  let { stats, elapsed = "", model = null, agent, fuel, children }: Props = $props();
</script>

<StatusBar>
  {@render children?.()}
  {#if stats}<ConversationStats {stats} {elapsed} />{/if}
  {#if agent}
    {@render agent()}
  {:else}
    {#if model && "pick" in model}
      <ModelPicker threadId={model.pick.threadId} running={model.pick.running} />
    {:else if model}
      <span class="model" title={model.title}>{model.name}</span>
    {/if}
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
</style>
