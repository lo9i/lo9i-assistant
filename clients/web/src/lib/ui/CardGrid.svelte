<script lang="ts">
  import type { Snippet } from "svelte";
  import { t } from "$lib/i18n.svelte";
  import type { CardLayout } from "$lib/card";
  import { useSettingsCards } from "$lib/settingsCards.svelte";
  import Confirm from "./Confirm.svelte";

  // The cards of one of the app's pages, or of one of Settings' tabs: lo9i's grid (<lo9i-cards>, docs/page-cards.md), where
  // the user moves, resizes and collapses them, its layout kept by the daemon under `tab`, an id no other page has. Its
  // children are Card.svelte's, with nothing around them.
  type Props = {
    tab: string;
    /** The page or tab, as its name shows. */
    label: string;
    children: Snippet;
    /** The user laid the cards out, or went back to the original one (null). */
    onchange?: (cards: CardLayout[] | null) => void;
  };
  let { tab, label, children, onchange }: Props = $props();
  const cards = useSettingsCards();
  const layout = $derived(cards.layout(tab));
  let resetting = $state(false);

  function change(next: CardLayout[] | null): void {
    void cards.keep(tab, next);
    onchange?.(next);
  }

  /** Asks to go back to the original layout, as the button under the cards does. */
  export function reset(): void {
    resetting = true;
  }

  // A link to a card (Settings#voice-calls) shows what's in it, once it's known to be collapsed; the user may collapse it
  // after.
  let followed = false;
  $effect(() => {
    if (followed || layout === undefined) return;
    followed = true;
    const linked = layout?.find((card) => `#${card.id}` === location.hash);
    if (layout && linked?.collapsed) change(layout.map((card) => (card === linked ? { ...card, collapsed: false } : card)));
  });
</script>

<lo9i-cards {layout} onlayoutchange={(e: CustomEvent<CardLayout[]>) => change(e.detail)} onlayoutreset={() => (resetting = true)}>
  {@render children()}
</lo9i-cards>

{#if resetting}
  <Confirm
    title={t("cards.resetTitle")}
    text={t("cards.resetText", { page: label })}
    action={t("prompt.resetAction")}
    onanswer={(yes) => {
      resetting = false;
      if (yes) change(null);
    }}
  />
{/if}
