<script lang="ts">
  import ChevronLeft from "@lucide/svelte/icons/chevron-left";
  import { tooltip, type TipSide } from "$lib/tooltip";

  // Collapses the sidebar or the side panel to its strip, and expands it again: the chevron points where it goes, to
  // the edge (`edge`) it sits against, and away from it once collapsed.
  type Props = {
    edge: "left" | "right" | "top";
    collapsed: boolean;
    label: string;
    title?: string;
    /** Shows its title as lo9i's tooltip, on that side, in place of the browser's. */
    tip?: TipSide;
    onclick: () => void;
  };
  let { edge, collapsed, label, title = label, tip, onclick }: Props = $props();
</script>

<button
  type="button"
  class="collapse {edge}"
  class:turned={collapsed}
  aria-label={label}
  aria-expanded={!collapsed}
  title={tip ? undefined : title}
  {onclick}
  {@attach tip && tooltip(title, tip)}
>
  <ChevronLeft size={18} />
</button>

<style>
  .collapse {
    --turn: 0deg;
    display: grid;
    place-items: center;
    flex: none;
    width: 28px;
    height: 28px;
    padding: 0;
    border: 0;
    border-radius: var(--radius-sm);
    background: none;
    color: var(--color-text-muted);
    cursor: pointer;
    transform: rotate(var(--turn));
    transition:
      background 0.12s ease,
      transform 0.18s ease;
  }
  .collapse:hover {
    background: var(--color-bg-hover-ghost);
  }
  .right {
    --turn: 180deg;
  }
  .top {
    --turn: 90deg;
  }
  .turned {
    transform: rotate(calc(var(--turn) + 180deg));
  }
</style>
