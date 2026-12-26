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
  import PanelCard from "../PanelCard.svelte";
  import PanelCards from "../PanelCards.svelte";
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

<PanelCards>
  {#each cards as card (card.key)}
    {@const Icon = ICONS[card.kind]}
    <PanelCard
      title={card.title}
      hint={hint(card)}
      status={card.status}
      current={card.key === shown}
      line={card.line}
      onopen={() => onopen(card)}
    >
      {#snippet action()}<CardAction {threadId} {card} {onremoved} />{/snippet}
      {#snippet meta()}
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
      {/snippet}
    </PanelCard>
  {/each}
</PanelCards>

<style>
  .status {
    flex: 1 0 auto;
    max-width: 100%;
  }
  .status,
  .by {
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
</style>
