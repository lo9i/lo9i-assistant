<script lang="ts">
  import CircleCheck from "@lucide/svelte/icons/circle-check";
  import CircleStop from "@lucide/svelte/icons/circle-stop";
  import CircleX from "@lucide/svelte/icons/circle-x";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import MessageCircleQuestion from "@lucide/svelte/icons/message-circle-question-mark";
  import type { BackgroundSubagent } from "$lib/api/types";

  // A background subagent's status as an icon in its colour: a spinner while it works, the sidebar's question while
  // it waits for the user. Its words go beside it.
  let { status }: { status: BackgroundSubagent["status"] } = $props();
</script>

<span class="mark mark--{status}" aria-hidden="true">
  {#if status === "running"}
    <LoaderCircle size={13} class="spin" />
  {:else if status === "waiting"}
    <MessageCircleQuestion size={13} />
  {:else if status === "done"}
    <CircleCheck size={13} />
  {:else if status === "failed"}
    <CircleX size={13} />
  {:else}
    <CircleStop size={13} />
  {/if}
</span>

<style>
  .mark {
    display: inline-flex;
    flex: none;
    color: var(--color-text-faint);
  }
  .mark--running,
  .mark--waiting {
    color: var(--color-accent);
  }
  .mark--done {
    color: var(--color-success);
  }
  .mark--failed {
    color: var(--color-danger);
  }
  .mark :global(.spin) {
    animation: spin 1s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .mark :global(.spin) {
      animation: none;
    }
  }
</style>
