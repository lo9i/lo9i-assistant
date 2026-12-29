<script lang="ts">
  import { beforeNavigate, goto } from "$app/navigation";
  import { t } from "$lib/i18n.svelte";
  import Confirm from "./Confirm.svelte";

  // Asks before going to another of the app's pages while there are changes the user hasn't saved. Leaving the app itself
  // (a reload, a closed tab), the browser asks, when `unload`: not for a plugin's page, which asks from its own frame.
  type Props = {
    unsaved: boolean;
    /** What has them, for the question. */
    name: string;
    unload?: boolean;
    /** The user left without saving them. */
    onleave: () => void;
  };
  let { unsaved, name, unload = true, onleave }: Props = $props();
  let to = $state<URL | null>(null);

  beforeNavigate((navigation) => {
    if (!unsaved) return;
    if (navigation.willUnload) {
      if (unload) navigation.cancel();
      return;
    }
    if (!navigation.to) return;
    navigation.cancel();
    to = navigation.to.url;
  });

  function answered(yes: boolean): void {
    const going = to;
    to = null;
    if (!yes || !going) return;
    onleave();
    void goto(going);
  }
</script>

{#if to}
  <Confirm title={t("unsaved.title")} text={t("unsaved.text", { name })} action={t("unsaved.leave")} onanswer={answered} />
{/if}
