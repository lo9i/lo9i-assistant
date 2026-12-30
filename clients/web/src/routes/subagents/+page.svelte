<script lang="ts">
  import { page } from "$app/state";
  import { untrack } from "svelte";
  import Bot from "@lucide/svelte/icons/bot";
  import type { AgentSubagent, BackgroundSubagent, TaskSession } from "$lib/api/types";
  import { working as taskWorking } from "$lib/chat/codingTasks";
  import { agentDoing, agentKey, conversationTitle, doing, taskTitle, working, worked } from "$lib/chat/subagents";
  import { revealedCall } from "$lib/chat/revealedCall.svelte";
  import { clock } from "$lib/clock.svelte";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { duration } from "$lib/duration";
  import { localTime } from "$lib/health";
  import { t } from "$lib/i18n.svelte";
  import { iconColor, installedIcon } from "$lib/pluginIcons";
  import Card from "$lib/ui/Card.svelte";
  import CardGrid from "$lib/ui/CardGrid.svelte";
  import Confirm from "$lib/ui/Confirm.svelte";
  import EmptyState from "$lib/ui/EmptyState.svelte";
  import SearchField from "$lib/ui/SearchField.svelte";
  import TopBar from "$lib/ui/TopBar.svelte";
  import { openConversation } from "$lib/ui/openConversation";
  import ActiveOnly from "$lib/ui/chat/subagents/ActiveOnly.svelte";
  import StatusMark from "$lib/ui/chat/subagents/StatusMark.svelte";
  import SubagentView from "$lib/ui/chat/subagents/SubagentView.svelte";
  import TaskSessionView from "$lib/ui/chat/tasks/TaskSessionView.svelte";

  // Every conversation's background subagents (core/background_subagents/) and coding agents' sessions (start_task,
  // core/agent_tasks/beside.py), newest first: what each is doing, the conversation it works for, when it started and
  // ended. The one picked shows on the right as its tab in the conversation shows it: a subagent to answer what it
  // waits for, stop it or remove it; a coding session with its work and a box to write to its agent. At first only those
  // still at it are listed; the Active filter off lists those that ended too. With them, the subagents coding agents sent
  // off themselves (Claude Code's Agent tool): picked, its session shows opened at the call that started it.
  type Row =
    | { kind: "subagent"; key: string; started: number; subagent: BackgroundSubagent }
    | { kind: "task"; key: string; started: number; session: TaskSession }
    | { kind: "agent"; key: string; started: number; subagent: AgentSubagent };

  const { client, chats, notices } = useDaemon();
  const subagents = resource((c) => c.subagents.list(), ["subagents"]);
  // A step of theirs comes as `agent_task_progress`, which the line of what each is doing follows.
  const sessions = resource((c) => c.tasks.everywhere(), ["tasks_beside", "agent_task_progress"]);
  const fromAgents = resource((c) => c.tasks.subagents(), ["tasks_beside", "agent_task_progress"]);
  // For the title of the conversation each works for.
  const conversations = resource((c) => c.conversations.list(), ["conversations"]);
  // For the colour of a coding agent's plugin's icon (Claude Code's orange), as beside its conversation.
  const servers = resource((c) => c.mcp.servers(), ["mcp"]);
  const time = clock();
  // A link can open a subagent with ?id=<its id>.
  const linked = page.url.searchParams.get("id");
  let picked = $state<string | null>(linked);
  // A link to one opens it whether it ended or not.
  let activeOnly = $state(linked === null);
  let query = $state("");
  // The coding session whose Stop is being asked about.
  let stopping = $state<TaskSession | null>(null);
  const loaded = $derived(subagents.data && sessions.data ? { subagents: subagents.data, sessions: sessions.data } : null);
  const rows = $derived(
    loaded
      ? [
          ...loaded.subagents.map((s): Row => ({ kind: "subagent", key: s.id, started: Date.parse(s.started_at), subagent: s })),
          ...loaded.sessions.map((s): Row => ({ kind: "task", key: taskKey(s), started: Date.parse(s.started_at), session: s })),
          ...(fromAgents.data ?? []).map((s): Row => ({ kind: "agent", key: agentKey(s), started: Date.parse(s.started_at), subagent: s })),
        ].sort((a, b) => b.started - a.started)
      : [],
  );
  const active = $derived(activeOnly ? rows.filter(busy) : rows);
  const shown = $derived(active.filter((r) => searched(r).toLowerCase().includes(query.trim().toLowerCase())));
  const row = $derived(shown.find((r) => r.key === picked) ?? shown[0]);
  // A coding agent's subagent picked opens its session at the call that started it.
  // By its key, so its list loaded again doesn't scroll back to it.
  const revealing = $derived(row?.kind === "agent" ? row.key : null);
  $effect(() => {
    if (revealing === null) return;
    const subagent = untrack(() => (row?.kind === "agent" ? row.subagent : null));
    if (subagent) revealedCall.ask(subagent.thread_id, subagent.session_id, subagent.id);
  });

  function sessionOf(subagent: AgentSubagent): TaskSession | undefined {
    return sessions.data?.find((s) => s.thread_id === subagent.thread_id && s.id === subagent.session_id);
  }

  function taskKey(session: TaskSession): string {
    return `task:${session.thread_id}:${session.id}`;
  }

  function busy(row: Row): boolean {
    return row.kind === "task" ? taskWorking(row.session) : working(row.subagent);
  }

  // By task or conversation, and a coding session by its agent and folder too.
  function searched(row: Row): string {
    if (row.kind === "subagent") return `${row.subagent.task} ${title(row.subagent.thread_id)}`;
    if (row.kind === "agent") return `${row.subagent.agent} ${row.subagent.title} ${title(row.subagent.thread_id)}`;
    const s = row.session;
    return `${s.name} ${s.title} ${s.repository} ${title(s.thread_id)}`;
  }

  function title(threadId: string): string {
    return threadId === chats.inboxId ? t("subagentsPage.inbox") : conversationTitle(threadId, conversations.data ?? []);
  }

  function titled(row: Row): string {
    if (row.kind === "task") return row.session.title;
    return row.kind === "agent" ? row.subagent.title : taskTitle(row.subagent.task);
  }

  function folder(session: TaskSession): string {
    return session.repository.split("/").filter(Boolean).at(-1) ?? session.repository;
  }

  function accent(session: TaskSession): string {
    return iconColor(installedIcon(servers.data, session.agent)) ?? "var(--color-agent)";
  }

  async function act(action: () => Promise<unknown>): Promise<void> {
    try {
      await action();
    } catch (e) {
      notices.report(e);
    }
  }
</script>

<TopBar title={t("subagents.title")} />

<div class="cards-page">
  <CardGrid tab="subagents" label={t("subagents.title")}>
    <Card id="subagents" title={t("subagentsPage.title")} sub={t("subagentsPage.hint")} columns="rest" flush scrolls>
      {#snippet search()}<SearchField bind:value={query} label={t("subagentsPage.search")} />{/snippet}
      {#snippet actions()}<ActiveOnly bind:checked={activeOnly} />{/snippet}
      {#if subagents.error || sessions.error}
        <p class="error-text pad">{subagents.error || sessions.error}</p>
      {:else if loaded && rows.length === 0}
        <EmptyState icon={Bot} title={t("subagentsPage.none")} text={t("subagentsPage.noneHint")} />
      {:else if loaded && active.length === 0}
        <EmptyState icon={Bot} title={t("subagentsPage.noneActive")} text={t("subagentsPage.noneActiveHint")} />
      {:else if loaded}
        <table class="data-table data-table--picks">
          <thead
            ><tr
              ><th>{t("subagentsPage.status")}</th><th>{t("subagentsPage.task")}</th><th>{t("subagentsPage.conversation")}</th><th
                class="hide-narrow">{t("subagentsPage.when")}</th
              ></tr
            ></thead
          >
          <tbody>
            {#each shown as r (r.key)}
              <tr class:selected={r.key === row?.key} onclick={() => (picked = r.key)}>
                {#if r.kind === "subagent"}
                  {@const s = r.subagent}
                  <td>
                    <span class="state status--{s.status}"><StatusMark status={s.status} />{t(`subagents.status.${s.status}`)}</span>
                  </td>
                  <td class="task">
                    <button class="row-button" title={s.task} onclick={() => (picked = r.key)}>{taskTitle(s.task)}</button>
                    {#if doing(s)}<span class="doing text-caption" title={doing(s)}>{doing(s)}</span>{/if}
                  </td>
                  <td class="conversation">{@render conversation(s.thread_id)}</td>
                  <td class="when text-label hide-narrow">{worked(s.started_at, s.ended_at)}</td>
                {:else if r.kind === "agent"}
                  {@const s = r.subagent}
                  {@const session = sessionOf(s)}
                  <td>
                    <span class="state status--{s.status}"><StatusMark status={s.status} />{t(`subagents.status.${s.status}`)}</span>
                  </td>
                  <td class="task">
                    <button class="row-button" title="{s.agent} · {s.title}" onclick={() => (picked = r.key)}
                      ><span class="agent" style:--agent={session ? accent(session) : "var(--color-agent)"}>{s.agent}</span
                      >{s.title}</button
                    >
                    <span class="doing text-caption"
                      >{t("subagents.steps", { count: s.steps })}{agentDoing(s) ? ` · ${agentDoing(s)}` : ""}</span
                    >
                  </td>
                  <td class="conversation">{@render conversation(s.thread_id)}</td>
                  <td class="when text-label hide-narrow">{worked(s.started_at, s.ended_at)}</td>
                {:else}
                  {@const s = r.session}
                  <td>
                    <span class="state status--{s.status}"><StatusMark status={s.status} />{t(`subagents.status.${s.status}`)}</span>
                  </td>
                  <td class="task">
                    <button class="row-button" title="{s.name} · {s.title}" onclick={() => (picked = r.key)}
                      ><span class="agent" style:--agent={accent(s)}>{s.name}</span>{s.title}</button
                    >
                    <span class="doing text-caption" title={s.repository}>{folder(s)}{s.step ? ` · ${s.step}` : ""}</span>
                  </td>
                  <td class="conversation">{@render conversation(s.thread_id)}</td>
                  <td class="when text-label hide-narrow">{worked(s.started_at, s.ended_at)}</td>
                {/if}
              </tr>
            {:else}
              <tr><td colspan="4" class="text-meta">{t("common.noMatches")}</td></tr>
            {/each}
          </tbody>
        </table>
      {/if}
    </Card>
    {#if row}
      {@const work = row.kind === "task" ? row.session : row.subagent}
      {@const session = row.kind === "task" ? row.session : row.kind === "agent" ? sessionOf(row.subagent) : undefined}
      {@const glow = row.kind === "subagent" ? undefined : session ? accent(session) : "var(--color-agent)"}
      <Card id="subagent" title={titled(row)} style={glow && `--glow: ${glow}`}>
        {#snippet actions()}
          {#if row.kind === "task"}
            {#if taskWorking(row.session)}
              <button class="btn btn--ghost btn--sm" onclick={() => (stopping = row.session)}>{t("tasks.stop")}</button>
            {:else}
              <button
                class="btn btn--ghost btn--sm"
                title={t("tasks.closeHint")}
                onclick={() => act(() => client.tasks.remove(row.session.thread_id, row.session.id))}>{t("subagents.remove")}</button
              >
            {/if}
          {/if}
        {/snippet}
        <dl class="facts">
          <dt class="micro-label">{t("subagentsPage.conversation")}</dt>
          <dd>{@render conversation(work.thread_id)}</dd>
          {#if row.kind === "task"}
            <dt class="micro-label">{t("subagentsPage.folder")}</dt>
            <dd class="where" title={row.session.repository}>{folder(row.session)}</dd>
          {/if}
          <dt class="micro-label">{t("subagentsPage.started")}</dt>
          <dd>{localTime(work.started_at)}</dd>
          {#if work.ended_at}
            <dt class="micro-label">{t("subagentsPage.ended")}</dt>
            <dd>{localTime(work.ended_at)}</dd>
          {/if}
          <dt class="micro-label">{t("subagentsPage.took")}</dt>
          <dd>{duration(work.started_at, work.ended_at || time.now)}</dd>
        </dl>
        {#if row.kind === "subagent"}
          <div class="view">
            {#key row.key}
              <SubagentView id={row.subagent.id} />
            {/key}
          </div>
        {:else if session}
          <div class="view">
            {#key taskKey(session)}
              <TaskSessionView threadId={session.thread_id} {session} />
            {/key}
          </div>
        {/if}
      </Card>
    {:else}
      <Card id="subagent" title={t("subagents.one")}>
        <EmptyState icon={Bot} title={t("subagentsPage.noneSelected")} text={t("subagentsPage.noneSelectedHint")} />
      </Card>
    {/if}
  </CardGrid>
</div>

{#snippet conversation(id: string)}
  {#if id === chats.inboxId}
    <span class="text-label">{title(id)}</span>
  {:else}
    <button
      class="link"
      title={t("app.openItsConversation")}
      onclick={(e) => {
        e.stopPropagation();
        void openConversation(chats, notices, id);
      }}>{title(id)}</button
    >
  {/if}
{/snippet}

{#if stopping}
  {@const session = stopping}
  <Confirm
    title={t("tasks.stopTitle", { agent: session.name })}
    text={t("tasks.stopText")}
    action={t("tasks.stop")}
    onanswer={(yes) => {
      stopping = null;
      if (yes) void act(() => client.tasks.stop(session.thread_id, session.id));
    }}
  />
{/if}

<style>
  .state {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    white-space: nowrap;
  }
  .status--waiting {
    color: var(--color-warn);
  }
  .task {
    max-width: 0;
    width: 45%;
  }
  .task > * {
    display: block;
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .when {
    white-space: nowrap;
  }
  .doing,
  .where {
    font-family: var(--font-mono);
  }
  /* A coding session's agent, named before its title in its plugin's colour. */
  .agent {
    margin-right: 8px;
    padding: 0 6px;
    border: 1px solid color-mix(in srgb, var(--agent) 45%, transparent);
    border-radius: var(--radius-full);
    color: var(--agent);
    font-size: var(--font-size-xs);
    font-weight: 400;
  }
  .link {
    border: 0;
    background: none;
    padding: 0;
    color: var(--color-accent);
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .link:hover {
    text-decoration: underline;
  }
  dd .link {
    text-align: right;
  }
  /* Its work scrolls inside, over what's written to its agent. */
  .view {
    display: flex;
    flex-direction: column;
    height: calc(100dvh - var(--top-bar-height) - 300px);
    min-height: 360px;
  }
</style>
