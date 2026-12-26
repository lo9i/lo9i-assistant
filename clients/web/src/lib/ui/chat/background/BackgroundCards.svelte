<script lang="ts">
  import Bot from "@lucide/svelte/icons/bot";
  import Clock from "@lucide/svelte/icons/clock";
  import Puzzle from "@lucide/svelte/icons/puzzle";
  import SquareTerminal from "@lucide/svelte/icons/square-terminal";
  import { ended, working, type Card } from "$lib/chat/backgroundWork";
  import { checkTime } from "$lib/chat/followUps";
  import { clock } from "$lib/clock.svelte";
  import { duration } from "$lib/duration";
  import { t } from "$lib/i18n.svelte";
  import CardAction from "./CardAction.svelte";
  import StatusMark from "../subagents/StatusMark.svelte";

  // The side panel's Agents and Tasks: what a conversation has in the background, those of the tab, running first, then scheduled, then ended. A
  // compact card each: its title with Stop or Remove, its status with who does it (a coding agent with its folder) and
  // for how long, and in a line what it's doing or what came of it. A card opens its detail as a tab beside the chat; `shown` is the one showing there.
  type Props = {
    threadId: string;
    cards: Card[];
    shown: string | null;
    onopen: (card: Card) => void;
    onremoved: (card: Card) => void;
  };
  let { threadId, cards, shown, onopen, onremoved }: Props = $props();
  const time = clock();
  const ICONS = { subagent: Bot, coding_task: SquareTerminal, plugin: Puzzle, follow_up: Clock };

  function who(card: Card): string {
    const by = card.by || t(`backgroundWork.kind.${card.kind}`);
    const folder = card.folder.split("/").filter(Boolean).at(-1);
    return folder ? `${by} · ${folder}` : by;
  }

  /** What its lines may cut, whole. */
  function hint(card: Card): string {
    return [card.title, card.folder, card.line].filter(Boolean).join("\n");
  }
</script>

<ul class="cards">
  {#each cards as card (card.key)}
    {@const Icon = ICONS[card.kind]}
    <li>
      <div class="card status--{card.status}" class:shown={card.key === shown}>
        <span class="head">
          <button type="button" class="task" aria-current={card.key === shown} title={hint(card)} onclick={() => onopen(card)}
            >{card.title}</button
          >
          <CardAction {threadId} {card} {onremoved} />
        </span>
        <span class="top">
          {#if card.status === "scheduled"}
            <Clock size={13} aria-hidden="true" />
            <span class="status">{t("backgroundWork.at", { time: checkTime(card.startedAt) })}</span>
          {:else if card.folder}
            <!-- Its folder takes the word's room: the mark says it. -->
            {@const status = t(`subagents.status.${card.status}`)}
            <span class="mark" role="img" title={status} aria-label={status}><StatusMark status={card.status} /></span>
          {:else}
            <StatusMark status={card.status} />
            <span class="status">{t(`subagents.status.${card.status}`)}</span>
          {/if}
          <span class="by" class:wide={card.folder !== ""}><Icon size={12} aria-hidden="true" /> {who(card)}</span>
          {#if working(card) || (ended(card) && card.endedAt)}
            <span class="time">{duration(card.startedAt, card.endedAt || time.now)}</span>
          {/if}
        </span>
        {#if card.line}<span class="line">{card.line}</span>{/if}
      </div>
    </li>
  {/each}
</ul>

<style>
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
  .card {
    position: relative;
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
  .card:hover,
  .card.shown {
    background: var(--color-bg-hover-ghost);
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
  .head {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .top {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .status {
    flex: 1 0 auto;
    max-width: 100%;
  }
  .status,
  .by,
  .task,
  .line {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .by {
    flex: 0 1 auto;
  }
  .by.wide {
    flex: 1;
  }
  .mark {
    display: inline-flex;
    flex: none;
  }
  .by :global(svg) {
    vertical-align: -2px;
  }
  .time {
    flex: none;
  }
  .task {
    flex: 1;
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
    font-weight: 600;
    font-size: var(--font-size-sm);
  }
  /* The whole card opens it. */
  .task::after {
    content: "";
    position: absolute;
    inset: 0;
    border-radius: var(--radius-sm);
  }
  .task:focus-visible {
    outline: none;
  }
  .task:focus-visible::after {
    outline: 2px solid var(--color-accent);
  }
  .line {
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .status--waiting .line {
    color: var(--color-warn);
  }
  .status--failed .line {
    color: var(--color-danger);
  }
</style>
