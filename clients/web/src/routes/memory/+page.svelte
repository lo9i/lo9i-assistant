<script lang="ts">
  import Briefcase from "@lucide/svelte/icons/briefcase";
  import Lightbulb from "@lucide/svelte/icons/lightbulb";
  import Clock from "@lucide/svelte/icons/clock";
  import Heart from "@lucide/svelte/icons/heart";
  import MessageSquareText from "@lucide/svelte/icons/message-square-text";
  import Sparkles from "@lucide/svelte/icons/sparkles";
  import UserRoundPen from "@lucide/svelte/icons/user-round-pen";
  import Target from "@lucide/svelte/icons/target";
  import ThumbsDown from "@lucide/svelte/icons/thumbs-down";
  import UserRound from "@lucide/svelte/icons/user-round";
  import Users from "@lucide/svelte/icons/users";
  import type { CardLayout } from "$lib/card";
  import { aboutYouStep } from "$lib/aboutYou.svelte";
  import { startGetToKnowYou } from "$lib/chat/getToKnowYou";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import TopBar from "$lib/ui/TopBar.svelte";
  import MemoryList from "$lib/ui/memory/MemoryList.svelte";
  import ProfileSection from "$lib/ui/memory/ProfileSection.svelte";
  import CardGrid from "$lib/ui/CardGrid.svelte";
  import SettingsTabs from "$lib/ui/settings/SettingsTabs.svelte";
  import { showsOnAsk, some } from "$lib/settingsShown";

  // The profile sections (core/memory/profile.py); one the app doesn't know gets the person icon.
  const ICONS: Record<string, typeof UserRound> = {
    about: UserRound,
    people: Users,
    how_to_reply: MessageSquareText,
    routine: Clock,
    goals: Target,
    interests: Heart,
    dislikes: ThumbsDown,
    work: Briefcase,
  };

  // The assistant keeps this up to date from conversations; the user adds and edits items here too.
  const memory = resource((c) => c.memory.snapshot(), ["memory"]);
  const { chats, client, notices } = useDaemon();

  // What it saved on its own: facts.
  const facts = resource((c) => c.memory.facts(), ["memory"]);
  const factItems = $derived((facts.data ?? []).map((f) => ({ id: f.id, text: f.text, when: f.saved_at.slice(0, 10) })));

  async function saveSection(name: string, items: string[]): Promise<void> {
    try {
      await client.memory.setProfileSection(name, items);
    } catch (e) {
      notices.report(e);
    }
    memory.reload();
  }

  // The sections' order, which every app shows them in (core/memory/profile_order.py), is their cards': the user's as they
  // move them, the profile's own once they go back to the original layout.
  const PROFILE = "profile-";
  async function reorder(cards: CardLayout[] | null): Promise<void> {
    const order = (cards ?? []).filter((card) => card.id.startsWith(PROFILE)).map((card) => card.id.slice(PROFILE.length));
    if (cards && order.join() === memory.data?.profile_sections?.join()) return;
    await change(() => client.memory.setProfileOrder(order));
  }

  /** Lists reload from the `memory` event every change publishes. */
  async function change(call: () => Promise<unknown>): Promise<void> {
    try {
      await call();
    } catch (e) {
      notices.report(e);
    }
  }

  showsOnAsk(() => {
    if (!memory.data) return "";
    const { profile, profile_sections } = memory.data;
    const sections = (profile_sections ?? []).map((name) => `${name}: ${(profile?.[name] ?? []).join("; ") || "empty"}`);
    return [
      "Profile:",
      ...sections,
      `Saved facts: ${factItems.length}. The first: ${some(
        factItems.map((f) => f.text),
        10,
      )}`,
    ].join("\n");
  });
</script>

<!-- A settings tab of its own page. -->
<TopBar title={t("nav.settings")}>
  {#snippet actions()}
    <button class="btn btn--neutral" onclick={() => (aboutYouStep.open = true)}
      ><UserRoundPen size={16} /><span class="hide-narrow">{t("memoryPage.aboutYou")}</span></button
    >
    <button class="btn btn--primary" onclick={() => startGetToKnowYou(chats)}
      ><Sparkles size={16} /><span class="hide-narrow">{t("memoryPage.getToKnowMe")}</span></button
    >
  {/snippet}
</TopBar>

<div class="shell">
  <SettingsTabs active="memory" />
  <CardGrid tab="memory" label={t("settings.tabs.memory")} onchange={reorder}>
    {#if memory.data}
      {#each memory.data.profile_sections as name (name)}
        <ProfileSection
          {name}
          items={memory.data.profile?.[name] ?? []}
          Icon={ICONS[name] ?? UserRound}
          onsave={(items) => saveSection(name, items)}
        />
      {/each}
    {/if}
    <MemoryList
      id="saved-facts"
      title={t("memoryPage.facts")}
      sub={t("memoryPage.savedHint")}
      noun={t("memoryPage.fact")}
      items={factItems}
      Icon={Lightbulb}
      onedit={(id, text) => change(() => client.memory.editFact(id, text))}
      ondelete={(id) => change(() => client.memory.deleteFact(id))}
    />
  </CardGrid>
  {#each [memory.error, facts.error].filter(Boolean) as error (error)}<p class="error-text">{error}</p>{/each}
</div>

<style>
  .shell {
    display: flex;
    flex-direction: column;
    gap: 16px;
    padding: 0 16px 40px;
    max-width: 1600px;
    margin: 0 auto;
  }
</style>
