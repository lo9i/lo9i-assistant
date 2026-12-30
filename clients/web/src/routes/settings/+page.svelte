<script lang="ts">
  import { page } from "$app/state";
  import AgentDoneCard from "$lib/ui/settings/AgentDoneCard.svelte";
  import AssistantCard from "$lib/ui/settings/AssistantCard.svelte";
  import ContextBreakdown from "$lib/ui/settings/ContextBreakdown.svelte";
  import EmailCard from "$lib/ui/settings/EmailCard.svelte";
  import FolderPanelCard from "$lib/ui/settings/FolderPanelCard.svelte";
  import LanguageCard from "$lib/ui/settings/LanguageCard.svelte";
  import HostCard from "$lib/ui/settings/HostCard.svelte";
  import KeptKeysCard from "$lib/ui/settings/KeptKeysCard.svelte";
  import MicrophoneCard from "$lib/ui/settings/MicrophoneCard.svelte";
  import MoveCard from "$lib/ui/settings/MoveCard.svelte";
  import DevicesTab from "$lib/ui/settings/DevicesTab.svelte";
  import DiskCard from "$lib/ui/settings/DiskCard.svelte";
  import ProcessesCard from "$lib/ui/settings/ProcessesCard.svelte";
  import ApprovalsCard from "$lib/ui/settings/ApprovalsCard.svelte";
  import BackupModelsCard from "$lib/ui/settings/BackupModelsCard.svelte";
  import DispatchCard from "$lib/ui/settings/DispatchCard.svelte";
  import PluginRouterCard from "$lib/ui/settings/PluginRouterCard.svelte";
  import ModelCard from "$lib/ui/settings/ModelCard.svelte";
  import PromptCard from "$lib/ui/settings/PromptCard.svelte";
  import ProactiveCard from "$lib/ui/settings/ProactiveCard.svelte";
  import SessionsCard from "$lib/ui/settings/SessionsCard.svelte";
  import SpeechCard from "$lib/ui/settings/SpeechCard.svelte";
  import SpendingLimitsCard from "$lib/ui/settings/SpendingLimitsCard.svelte";
  import SpokenRepliesCard from "$lib/ui/settings/SpokenRepliesCard.svelte";
  import StartupCard from "$lib/ui/settings/StartupCard.svelte";
  import VoiceCallsCard from "$lib/ui/settings/VoiceCallsCard.svelte";
  import WebSearchCard from "$lib/ui/settings/WebSearchCard.svelte";
  import SandboxCard from "$lib/ui/settings/SandboxCard.svelte";
  import UsageTab from "$lib/ui/settings/UsageTab.svelte";
  import CardGrid from "$lib/ui/CardGrid.svelte";
  import SettingsTabs from "$lib/ui/settings/SettingsTabs.svelte";
  import TopBar from "$lib/ui/TopBar.svelte";
  import { t, type Key } from "$lib/i18n.svelte";
  import { theme, type ThemePreference } from "$lib/theme.svelte";

  const TABS = ["general", "model", "context", "audio", "system", "clients", "devices", "usage"] as const;
  const THEMES: Array<[ThemePreference, Key]> = [
    ["dark", "settings.dark"],
    ["light", "settings.light"],
    ["system", "settings.system"],
  ];
  const tab = $derived(TABS.find((t) => t === page.url.searchParams.get("tab")) ?? "general");
</script>

<TopBar title={t("nav.settings")} />

<div class="shell">
  <div class="bar">
    <SettingsTabs active={tab} />
    <!-- Kept in this browser. -->
    <div class="tabs" role="radiogroup" aria-label={t("settings.theme")} title={t("settings.themeHint")}>
      {#each THEMES as [value, label] (value)}
        <button
          role="radio"
          aria-checked={theme.preference === value}
          class:active={theme.preference === value}
          onclick={() => theme.set(value)}
        >
          {t(label)}
        </button>
      {/each}
    </div>
  </div>
  {#key tab}
    <CardGrid {tab} label={t(`settings.tabs.${tab}`)}>
      {#if tab === "general"}
        <AssistantCard />
        <ProactiveCard />
        <LanguageCard />
        <StartupCard />
        <AgentDoneCard />
        <WebSearchCard />
        <FolderPanelCard />
        <EmailCard />
        <SandboxCard />
      {:else if tab === "model"}
        <ModelCard />
        <BackupModelsCard />
        <DispatchCard />
        <PluginRouterCard />
        <SpendingLimitsCard />
      {:else if tab === "context"}
        <!-- What the context is made of, the ring and what the part picked lists, then the texts it starts with on the
             whole width, which the editor needs. -->
        <ContextBreakdown />
        <PromptCard />
      {:else if tab === "system"}
        <!-- The processes and the approvals asked on the whole width: their commands need room. -->
        <MoveCard />
        <HostCard />
        <KeptKeysCard />
        <DiskCard />
        <ProcessesCard />
        <ApprovalsCard />
      {:else if tab === "clients"}
        <SessionsCard />
      {:else if tab === "devices"}
        <DevicesTab />
      {:else if tab === "usage"}
        <UsageTab />
      {:else}
        <SpeechCard />
        <SpokenRepliesCard />
        <VoiceCallsCard />
        <MicrophoneCard />
      {/if}
    </CardGrid>
  {/key}
</div>

<style>
  .shell {
    display: flex;
    flex-direction: column;
    gap: 24px;
    padding: 0 16px 40px;
    max-width: 1600px;
    margin: 0 auto;
  }
  .bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
  }
</style>
