<script lang="ts">
  import MessageSquare from "@lucide/svelte/icons/message-square";
  import Clock from "@lucide/svelte/icons/clock";
  import X from "@lucide/svelte/icons/x";
  import type { Card } from "$lib/chat/backgroundWork";
  import { t } from "$lib/i18n.svelte";
  import StatusMark from "./subagents/StatusMark.svelte";

  // Over the chat while background items are open beside it: the chat, then a tab per item. One shows at a time
  // (`shown`, null for the chat); each item's says how it's doing before its title, and closes.
  type Props = { cards: Card[]; shown: string | null; onshow: (key: string | null) => void; onclose: (key: string) => void };
  let { cards, shown, onshow, onclose }: Props = $props();
</script>

<div class="strip">
  <div class="tabs" role="tablist" aria-label={t("detailTabs.title")}>
    <button type="button" role="tab" aria-selected={shown === null} class:active={shown === null} onclick={() => onshow(null)}
      ><MessageSquare size={12} aria-hidden="true" />{t("nav.chat")}</button
    >
    {#each cards as card (card.key)}
      <span class="tab" class:active={shown === card.key} role="presentation">
        <button type="button" role="tab" class="name" aria-selected={shown === card.key} title={card.title} onclick={() => onshow(card.key)}
          >{#if card.status === "scheduled"}<Clock size={13} aria-hidden="true" />{:else}<StatusMark status={card.status} />{/if}<span
            class="title">{card.title}</span
          ></button
        >
        <button
          type="button"
          class="close"
          title={t("detailTabs.close", { title: card.title })}
          aria-label={t("detailTabs.close", { title: card.title })}
          onclick={() => onclose(card.key)}><X size={12} /></button
        >
      </span>
    {/each}
  </div>
</div>

<style>
  .strip {
    flex: none;
    padding: 8px 12px 0;
    overflow-x: auto;
  }
  .tabs button {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    flex: none;
  }
  .tab {
    display: inline-flex;
    align-items: center;
    flex: none;
    border-radius: var(--radius-sm);
  }
  .tab.active .name {
    color: var(--color-text-primary);
  }
  .tabs .name {
    max-width: 240px;
    padding-right: 4px;
  }
  .title {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .tabs .close {
    padding: 6px;
  }
  .tabs .close:hover {
    color: var(--color-text-primary);
  }
</style>
