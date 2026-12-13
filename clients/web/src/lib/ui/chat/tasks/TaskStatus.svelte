<script lang="ts">
  import type { TaskSession } from "$lib/api/types";
  import { clock } from "$lib/clock.svelte";
  import { duration } from "$lib/duration";
  import { t } from "$lib/i18n.svelte";
  import FuelGauge from "../FuelGauge.svelte";
  import StatusBar from "../StatusBar.svelte";
  import StatusEnd from "../StatusEnd.svelte";

  // A coding session's status line under its message box, laid out as the conversation's (ChatPanel): how long it's
  // been at it, or was until it `ended`, where the conversation's figures are (ConversationStats); the model its
  // worker says it runs on where the conversation's model is (ModelPicker, in its colour, but only named: it's the
  // agent's to pick); and how full its agent's context is at the right end, a dash until its worker says. How it's
  // doing is its row's in the panel above.
  type Props = { session: TaskSession; ended: string };
  let { session, ended }: Props = $props();
  const time = clock();
</script>

<StatusBar>
  <span class="elapsed" title={t("tasks.elapsedHint")}>{duration(session.started_at, ended || time.now)}</span>
  {#if session.model}
    <span class="model" title={t("tasks.modelHint", { agent: session.name })}>{session.model}</span>
  {/if}
  <StatusEnd
    ><FuelGauge
      tokens={session.context_tokens}
      limit={session.context_limit}
      heading={t("fuel.agentContext", { agent: session.name })}
      note={t("fuel.agentNote")}
    /></StatusEnd
  >
</StatusBar>

<style>
  /* As ConversationStats': the first to give way when the line runs short. */
  .elapsed {
    flex: 0 100 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    cursor: default;
    font-variant-numeric: tabular-nums;
  }
  /* As ModelPicker's name. */
  .model {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    color: #e5b931;
    cursor: default;
  }
</style>
