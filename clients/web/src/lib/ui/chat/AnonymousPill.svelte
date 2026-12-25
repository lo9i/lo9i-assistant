<script lang="ts">
  import HatGlasses from "@lucide/svelte/icons/hat-glasses";
  import { isAnonymous } from "$lib/chat/anonymous";
  import { t } from "$lib/i18n.svelte";

  // Beside the title of an anonymous conversation; nothing for any other.
  let { threadId }: { threadId: string } = $props();
</script>

{#if isAnonymous(threadId)}
  <span class="pill" title={t("anonymous.hint")}><HatGlasses size={12} />{t("anonymous.badge")}</span>
{/if}
