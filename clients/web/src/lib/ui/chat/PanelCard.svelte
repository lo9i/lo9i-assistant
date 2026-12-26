<script lang="ts">
  import type { Snippet } from "svelte";
  import type { Card } from "$lib/chat/backgroundWork";

  // A compact card in one of the side panel's lists (PanelCards): what's in the background (BackgroundCards) and the
  // files attached (Attachments). Its title opens it, pressed anywhere on the card.
  type Props = {
    title: string;
    /** What its lines may cut, whole. */
    hint: string;
    /** How it's doing, which its edge's colour says; neutral without one. */
    status?: Card["status"];
    /** Its detail shows beside the chat. */
    current?: boolean;
    /** What it opens, under it, shows. */
    expanded?: boolean;
    line?: string;
    onopen: () => void;
    /** Before its lines: a thumbnail. */
    lead?: Snippet;
    /** Beside its title: a button of its own, over the card's. */
    action?: Snippet;
    /** The line under its title. */
    meta: Snippet;
    /** What it opens under it. */
    children?: Snippet;
  };
  let { title, hint, status, current, expanded, line = "", onopen, lead, action, meta, children }: Props = $props();
</script>

<li>
  <div class={["card", status && `status--${status}`]} class:shown={current || expanded}>
    {@render lead?.()}
    <div class="lines">
      <span class="head">
        <button type="button" class="task" aria-current={current} aria-expanded={expanded} title={hint} onclick={onopen}>{title}</button>
        {@render action?.()}
      </span>
      <span class="top">{@render meta()}</span>
      {#if line}<span class="line">{line}</span>{/if}
    </div>
  </div>
  {@render children?.()}
</li>

<style>
  .card {
    position: relative;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px 10px;
    border: 1px solid color-mix(in srgb, var(--color-border) 70%, transparent);
    border-left: 3px solid var(--mark);
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--color-text-primary) 3%, transparent);
    --mark: var(--color-text-faint);
  }
  .lines {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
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
  .task,
  .line {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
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
