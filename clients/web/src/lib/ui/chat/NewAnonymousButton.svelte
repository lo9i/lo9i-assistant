<script lang="ts">
  import HatGlasses from "@lucide/svelte/icons/hat-glasses";
  import { t } from "$lib/i18n.svelte";

  // Beside New conversation: starts an anonymous one. `compact`: its icon alone, where the bar has little room.
  let { onclick, compact = false }: { onclick: () => void; compact?: boolean } = $props();
</script>

<button
  class="btn btn--ghost"
  class:btn--icon={compact}
  aria-label={t("anonymous.new")}
  title={`${t("anonymous.new")}. ${t("anonymous.hint")}`}
  {onclick}
  ><HatGlasses size={16} />{#if !compact}<span class="hide-narrow">{t("anonymous.badge")}</span>{/if}</button
>
