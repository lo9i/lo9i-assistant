<script lang="ts">
  import ScrollText from "@lucide/svelte/icons/scroll-text";
  import { useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import ContextSheet from "./ContextSheet.svelte";

  type Props = {
    threadId: string;
    /** Only its icon, as a pane's header has room for. */
    compact?: boolean;
  };
  let { threadId, compact = false }: Props = $props();

  const { client } = useDaemon();
  let open = $state(false);
</script>

<button
  class="btn btn--ghost"
  class:btn--icon={compact}
  class:btn--sm={compact}
  aria-label={t("context.button")}
  title={t("context.buttonHint")}
  aria-pressed={open}
  onclick={() => (open = !open)}
>
  <ScrollText size={compact ? 14 : 16} />{#if !compact}<span class="hide-narrow">{t("context.button")}</span>{/if}
</button>
{#if open}
  {#key threadId}
    <ContextSheet load={() => client.conversations.context(threadId)} onclose={() => (open = false)} />
  {/key}
{/if}
