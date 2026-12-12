<script lang="ts">
  import Bell from "@lucide/svelte/icons/bell";
  import { t } from "$lib/i18n.svelte";
  import { replyNotices } from "$lib/replyNotices.svelte";

  // A slim offer to let the browser show notifications, while they're on here and the browser hasn't decided. The
  // click asks right away, within the gesture, since Chrome shows its prompt only then; granted or denied, it goes.
</script>

{#if replyNotices.barShown}
  <div class="bar surface--glass" role="status">
    <Bell size={14} />
    <span>{t("notificationsBar.text")}</span>
    <button class="btn btn--sm btn--primary" onclick={() => replyNotices.ask()}>{t("notificationsBar.enable")}</button>
  </div>
{/if}

<style>
  .bar {
    position: fixed;
    top: 10px;
    right: 16px;
    z-index: var(--z-popover);
    display: flex;
    align-items: center;
    gap: 8px;
    max-width: calc(100vw - 32px);
    padding: 4px 4px 4px 12px;
    border-color: color-mix(in srgb, var(--color-accent) 45%, var(--surface-glass-border));
    color: var(--color-text-muted);
    font-size: var(--font-size-sm);
  }
</style>
