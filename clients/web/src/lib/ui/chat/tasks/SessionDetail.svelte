<script lang="ts">
  import type { TaskSession } from "$lib/api/types";
  import { working } from "$lib/chat/codingTasks";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { iconColor, installedIcon } from "$lib/pluginIcons";
  import Confirm from "$lib/ui/Confirm.svelte";
  import StatusMark from "../subagents/StatusMark.svelte";
  import TaskSessionView from "./TaskSessionView.svelte";

  // A coding session in its tab beside the chat: its agent, its folder and how it's doing, Stop while it works (asked
  // first), else Remove (`onremoved` then closes the tab), over its work and the box to write to its agent. Its accents
  // in the agent's own colour, its plugin's icon's (Claude Code's orange), not the app's.
  type Props = { threadId: string; session: TaskSession; onremoved: () => void };
  let { threadId, session, onremoved }: Props = $props();
  const { client, notices } = useDaemon();
  const servers = resource((c) => c.mcp.servers(), ["mcp"]);
  const accent = $derived(iconColor(installedIcon(servers.data, session.agent)) ?? "var(--color-agent)");
  let stopping = $state(false);

  async function stop(yes: boolean): Promise<void> {
    stopping = false;
    if (!yes) return;
    try {
      await client.tasks.stop(threadId, session.id);
    } catch (e) {
      notices.report(e);
    }
  }

  async function remove(): Promise<void> {
    try {
      await client.tasks.remove(threadId, session.id);
      onremoved();
    } catch (e) {
      notices.report(e);
    }
  }
</script>

<div class="detail" style:--glow={accent} style:--color-accent={accent}>
  <header>
    <StatusMark status={session.status} />
    <span class="agent">{session.name}</span>
    <span class="text-caption">{t(`tasks.status.${session.status}`)}</span>
    <span class="where" title={session.repository}>{session.repository}</span>
    {#if working(session)}
      <button class="btn btn--ghost btn--sm" title={t("tasks.stopText")} onclick={() => (stopping = true)}>{t("tasks.stop")}</button>
    {:else}
      <button class="btn btn--ghost btn--sm" title={t("tasks.closeHint")} onclick={remove}>{t("subagents.remove")}</button>
    {/if}
  </header>
  <TaskSessionView {threadId} {session} />
</div>

{#if stopping}
  <Confirm title={t("tasks.stopTitle", { agent: session.name })} text={t("tasks.stopText")} action={t("tasks.stop")} onanswer={stop} />
{/if}

<style>
  .detail {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-width: 0;
    min-height: 0;
  }
  header {
    display: flex;
    align-items: center;
    gap: 8px;
    padding-bottom: 6px;
    border-bottom: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
  }
  .agent {
    flex: none;
    font-weight: 600;
    color: var(--glow);
  }
  .where {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--color-text-faint);
    font-family: var(--font-mono);
    font-size: var(--font-size-xs);
  }
</style>
