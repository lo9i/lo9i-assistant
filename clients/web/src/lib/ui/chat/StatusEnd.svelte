<script lang="ts">
  import type { Snippet } from "svelte";

  // The status bar's right end, where a context meter (FuelGauge) sits: ChatFooter's, under the conversation's message
  // box and a coding session's. A box of its own, centred in the bar: inline, the ring (no text, so no baseline) would
  // sit on the line's baseline, below the others.
  let { children }: { children: Snippet } = $props();
</script>

<span class="end">{@render children()}</span>

<style>
  .end {
    display: flex;
    align-items: center;
    flex: none;
    margin-left: auto;
  }
  /* With little room (StatusBar's container), the ring, centred under the message box's send button rather than at
   the bar's very edge: the button's centre is 21px in from the box's edge (6px padding, half its 30px), the ring's 8px. */
  @container status-bar (max-width: 640px) {
    .end {
      margin-right: 13px;
    }
  }
</style>
