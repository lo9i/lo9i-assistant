<script lang="ts">
  import type { TaskSession } from "$lib/api/types";
  import { resource } from "$lib/daemon.svelte";
  import { iconColor, installedIcon } from "$lib/pluginIcons";
  import TaskSessionView from "./TaskSessionView.svelte";

  // A coding session in its tab beside the chat: its work and the box to write to its agent, its accents in the agent's
  // own colour, its plugin's icon's (Claude Code's orange), not the app's. The tab says how it's doing; its card in the
  // side panel, its agent and folder, with Stop and Remove.
  type Props = { threadId: string; session: TaskSession };
  let { threadId, session }: Props = $props();
  const servers = resource((c) => c.mcp.servers(), ["mcp"]);
  const accent = $derived(iconColor(installedIcon(servers.data, session.agent)) ?? "var(--color-agent)");
</script>

<div class="detail" style:--glow={accent} style:--color-accent={accent}>
  <TaskSessionView {threadId} {session} />
</div>

<style>
  .detail {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-width: 0;
    min-height: 0;
  }
</style>
