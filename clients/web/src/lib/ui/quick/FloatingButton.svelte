<script lang="ts">
  import type { Snippet } from "svelte";
  import { tooltip } from "$lib/tooltip";

  // A quick button in the sidebar's bottom bar.
  type Props = {
    label: string;
    /** What it's for, in its tooltip under its label. */
    about?: string;
    tone?: string;
    onclick: () => void;
    children: Snippet;
  };
  let { label, about, tone = "", onclick, children }: Props = $props();
</script>

<button class="bar-item fab {tone}" aria-label={label} {onclick} {@attach tooltip({ name: label, about }, "right")}
  >{@render children()}</button
>

<style>
  .fab.listening {
    background: var(--color-danger);
    color: #fff;
    animation: pulse 1.4s ease-in-out infinite;
  }
  /* What its run waits for, hidden without an answer: pressing it opens that again. */
  .fab.waiting {
    color: var(--color-accent);
    box-shadow: 0 0 0 2px color-mix(in srgb, var(--color-accent) 45%, transparent);
  }
  .fab :global(.spin) {
    animation: spin 1s linear infinite;
  }
  @keyframes pulse {
    50% {
      box-shadow: 0 0 0 6px color-mix(in srgb, var(--color-danger) 20%, transparent);
    }
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
</style>
