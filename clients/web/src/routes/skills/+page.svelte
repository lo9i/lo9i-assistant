<script lang="ts">
  import { t } from "$lib/i18n.svelte";
  import SkillImports from "$lib/ui/SkillImports.svelte";
  import SkillsList from "$lib/ui/SkillsList.svelte";
  import TopBar from "$lib/ui/TopBar.svelte";
  import CardGrid from "$lib/ui/CardGrid.svelte";
  import SettingsTabs from "$lib/ui/settings/SettingsTabs.svelte";
</script>

<!-- A settings tab of its own page. Skills from the extras are installed in Settings → Plugins. -->
<TopBar title={t("nav.settings")} />

<div class="shell">
  <SettingsTabs active="skills" />
  <CardGrid tab="skills" label={t("settings.tabs.skills")}>
    <SkillsList />
    <SkillImports />
  </CardGrid>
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
