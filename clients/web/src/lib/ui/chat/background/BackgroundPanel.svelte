<script lang="ts">
  import Bot from "@lucide/svelte/icons/bot";
  import Clock from "@lucide/svelte/icons/clock";
  import Layers from "@lucide/svelte/icons/layers";
  import Puzzle from "@lucide/svelte/icons/puzzle";
  import SquareTerminal from "@lucide/svelte/icons/square-terminal";
  import type { BackgroundItem } from "$lib/api/types";
  import { title, working } from "$lib/chat/backgroundWork";
  import { checkTime } from "$lib/chat/followUps";
  import { clock } from "$lib/clock.svelte";
  import { duration } from "$lib/duration";
  import { t } from "$lib/i18n.svelte";
  import { markdown } from "$lib/markdown";
  import SidePanel from "../SidePanel.svelte";
  import StatusMark from "../subagents/StatusMark.svelte";

  // Beside a conversation, opened from its status bar: everything it has in the background, as the daemon orders it
  // (running, scheduled, ended). A card each: its status and for how long, what it is and who does it, what it's doing
  // now, and once it ended what came of it: an agent's answer folded, a plugin's words (a download's file and size) and
  // what went wrong in full.
  type Props = { items: BackgroundItem[]; onclose: () => void };
  let { items, onclose }: Props = $props();
  const time = clock();
  const ICONS = { subagent: Bot, coding_task: SquareTerminal, plugin: Puzzle, follow_up: Clock };
</script>

<SidePanel name="background" label={t("backgroundWork.title")} hideLabel={t("backgroundWork.hide")} {onclose}>
  {#snippet header()}
    <Layers size={14} />
    <span class="title">{t("backgroundWork.title")}</span>
  {/snippet}
  <ul class="cards">
    {#each items as item (`${item.kind}:${item.id}`)}
      {@const Icon = ICONS[item.kind]}
      <li class="card status--{item.status}">
        <span class="top">
          {#if item.status === "scheduled"}
            <Clock size={13} />
            <span class="status">{t("backgroundWork.at", { time: checkTime(item.started_at) })}</span>
          {:else}
            <StatusMark status={item.status} />
            <span class="status">{t(`subagents.status.${item.status}`)}</span>
            {#if working(item) || item.ended_at}
              <span>{duration(item.started_at, item.ended_at || time.now)}</span>
            {/if}
          {/if}
        </span>
        <span class="task" title={item.title}>{title(item)}</span>
        <span class="kind"
          ><Icon size={12} aria-hidden="true" />{t(`backgroundWork.kind.${item.kind}`)}{#if item.by}<span> · {item.by}</span>{/if}</span
        >
        {#if item.status === "waiting"}
          <span class="doing asks">{t("subagents.waitingForYou")}</span>
        {:else if item.step}
          <span class="doing" title={item.step}>{item.step}</span>
        {/if}
        {#if item.result}
          {#if item.status === "done" && item.kind !== "plugin"}
            <details>
              <summary>{t("backgroundWork.result")}</summary>
              <div class="prose">{@html markdown(item.result)}</div>
            </details>
          {:else}
            <span class="result">{item.result}</span>
          {/if}
        {/if}
      </li>
    {/each}
  </ul>
</SidePanel>

<style>
  .title {
    flex: 1;
    min-width: 0;
    font-weight: 600;
    color: var(--color-text-primary);
  }
  .cards {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    list-style: none;
    margin: 0;
    padding: 6px 0 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
    border-top: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
  }
  /* As the subagents' cards (SubagentsPanel), read rather than pressed. */
  .card {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 8px 10px;
    border: 1px solid color-mix(in srgb, var(--color-border) 70%, transparent);
    border-left: 3px solid var(--mark);
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--color-text-primary) 3%, transparent);
    --mark: var(--color-text-faint);
  }
  .status--running {
    --mark: var(--color-accent);
  }
  .status--waiting {
    --mark: var(--color-warn);
  }
  .status--done {
    --mark: var(--color-success);
  }
  .status--stopped {
    --mark: var(--color-text-muted);
  }
  .status--failed {
    --mark: var(--color-danger);
  }
  .top,
  .kind {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .status {
    flex: 1;
  }
  .task {
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    overflow-wrap: anywhere;
    font-weight: 600;
    font-size: var(--font-size-sm);
  }
  .doing {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-family: var(--font-mono);
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .asks {
    font-family: inherit;
    color: var(--color-warn);
  }
  .result,
  details {
    overflow-wrap: anywhere;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .result {
    white-space: pre-wrap;
  }
  .status--failed .result {
    color: var(--color-danger);
  }
  summary {
    cursor: pointer;
  }
</style>
