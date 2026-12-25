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
  import StatusMark from "../subagents/StatusMark.svelte";

  // The side panel's Tasks: all a conversation has in the background, running first, then scheduled, then ended. A
  // compact card each: its title, its status with who does it and for how long, and in a line what it's doing or what
  // came of it. A card opens its detail as a tab beside the chat; `shown` is the one showing there.
  type Props = { cards: Card[]; shown: string | null; onopen: (card: Card) => void };
  let { cards, shown, onopen }: Props = $props();
  const time = clock();
  const ICONS = { subagent: Bot, coding_task: SquareTerminal, plugin: Puzzle, follow_up: Clock };
</script>

<ul class="cards">
  {#each cards as card (card.key)}
    {@const Icon = ICONS[card.kind]}
    <li>
      <button type="button" class="card status--{card.status}" aria-current={card.key === shown} onclick={() => onopen(card)}>
        <span class="task" title={card.title}>{card.title}</span>
        <span class="top">
          {#if card.status === "scheduled"}
            <Clock size={13} aria-hidden="true" />
            <span class="status">{t("backgroundWork.at", { time: checkTime(card.startedAt) })}</span>
          {:else}
            <StatusMark status={card.status} />
            <span class="status">{t(`subagents.status.${card.status}`)}</span>
          {/if}
          <span class="by" title={t(`backgroundWork.kind.${card.kind}`)}
            ><Icon size={12} aria-hidden="true" /> {card.by || t(`backgroundWork.kind.${card.kind}`)}</span
          >
          {#if working(card) || (ended(card) && card.endedAt)}
            <span class="time">{duration(card.startedAt, card.endedAt || time.now)}</span>
          {/if}
        </span>
        {#if card.line}<span class="line" title={card.line}>{card.line}</span>{/if}
      </button>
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
    display: flex;
    flex-direction: column;
    gap: 4px;
    width: 100%;
    padding: 8px 10px;
    border: 1px solid color-mix(in srgb, var(--color-border) 70%, transparent);
    border-left: 3px solid var(--mark);
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--color-text-primary) 3%, transparent);
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
    --mark: var(--color-text-faint);
  }
  .card:hover,
  .card[aria-current="true"] {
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
  .by :global(svg) {
    vertical-align: -2px;
  }
  .time {
    flex: none;
  }
  .task {
    font-weight: 600;
    font-size: var(--font-size-sm);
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
