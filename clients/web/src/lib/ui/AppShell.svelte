<script lang="ts">
  import { onMount, type Snippet } from "svelte";
  import { aboutYouStep } from "$lib/aboutYou.svelte";
  import { provideUpdates } from "$lib/availableUpdates.svelte";
  import { announce } from "$lib/agentDone";
  import { goto } from "$app/navigation";
  import { resolve } from "$app/paths";
  import { agentDone, chime, popupsAllowed, systemNotice } from "$lib/agentDone.svelte";
  import type {
    AgentFinished,
    Asking,
    BackgroundEnded,
    Failing,
    JobFinished,
    RunFinished,
    SignedOut,
    SubagentChanged,
  } from "$lib/api/types";
  import { saveOpen, saveThread } from "$lib/chat/tabThread";
  import { external, provideDaemon, resource, type Daemon } from "$lib/daemon.svelte";
  import { failingNotice, signedOutNotice } from "$lib/health";
  import { language, t } from "$lib/i18n.svelte";
  import { page } from "$app/state";
  import { columnsOf } from "$lib/chat/cardLayout";
  import { conversationLayout } from "$lib/conversationLayout.svelte";
  import { askingNotice, noticeWanted, replyNotice, type ReplyNotice } from "$lib/replyNotices";
  import { behind, followPermission, replyNotices } from "$lib/replyNotices.svelte";
  import { openConversation } from "$lib/ui/openConversation";
  import { OPEN_PAGE } from "$lib/ui/openNow.svelte";
  import { quickPanel } from "$lib/ui/quick/openPanel.svelte";
  import { sidebar } from "$lib/sidebar.svelte";
  import AboutYouDialog from "./aboutYou/AboutYouDialog.svelte";
  import ConnectionBanner from "./ConnectionBanner.svelte";
  import Sidebar from "./Sidebar.svelte";
  import NotificationsBar from "./NotificationsBar.svelte";
  import KeptKeysDialog from "./plugins/KeptKeysDialog.svelte";
  import Toasts from "./Toasts.svelte";

  let { daemon, children }: { daemon: Daemon; children: Snippet } = $props();

  // The channel of scheduled jobs' runs (core/context.py), whose conversations aren't opened.
  const UNATTENDED = "worker";

  // The layout creates the daemon once and never replaces it.
  // svelte-ignore state_referenced_locally
  provideDaemon(daemon);
  // svelte-ignore state_referenced_locally
  const { chats, voice, text, hub, notices } = daemon;
  // svelte-ignore state_referenced_locally
  provideUpdates(daemon.client);
  const name = resource((client) => client.identity.name(), ["settings"]);
  // The language chosen in any app; until the daemon answers, the one this browser last had.
  const chosenLanguage = resource((client) => client.language.get(), ["settings"]);
  $effect(() => {
    if (chosenLanguage.data) language.use(chosenLanguage.data.language);
  });
  const open = external(chats.subscribe, chats.getSnapshot);
  const voiceThreadId = external(voice.subscribe, () => voice.getSnapshot().threadId);
  const textThreadId = external(text.subscribe, () => text.getSnapshot().threadId);

  $effect(() => {
    void open.current;
    saveOpen(chats.saved());
  });
  $effect(() => saveThread(voiceThreadId.current, "voice"));
  $effect(() => saveThread(textThreadId.current, "text"));
  $effect(() => {
    document.title = name.data || "lo9i";
  });
  $effect(() =>
    hub.on(["job"], (data) => {
      const job = data as JobFinished;
      notices.notify(t("app.jobFinished", { name: job.name, status: job.status }), job.status === "ok" ? "info" : "warning");
    }),
  );
  // Work started in a conversation opens it; a scheduled job's run is no conversation to open, nor the inbox, which
  // Chat never shows.
  $effect(() =>
    hub.on(["background_ended"], (data) => {
      const ended = data as BackgroundEnded;
      const open =
        ended.channel === UNATTENDED || ended.thread_id === chats.inboxId
          ? undefined
          : { label: t("app.openItsConversation"), run: () => void openConversation(chats, notices, ended.thread_id) };
      notices.notify(ended.text, ended.ok ? "info" : "warning", open);
    }),
  );
  // A background subagent starts waiting for the user's answer: its conversation's side panel has it. Once per wait,
  // not again for each request it waits on or when the daemon starts again.
  const subagentStatus = new Map<string, string>();
  $effect(() =>
    hub.on(["subagents"], (data) => {
      const changed = data as SubagentChanged;
      const before = subagentStatus.get(changed.id);
      subagentStatus.set(changed.id, changed.status);
      if (changed.status !== "waiting" || before === "waiting") return;
      const open = { label: t("app.openItsConversation"), run: () => void openConversation(chats, notices, changed.thread_id) };
      notices.notify(t("app.subagentWaiting"), "warning", open);
    }),
  );
  // Once the agent a conversation is handed to is done with the user's job: a sound and a pop-up, as Settings say.
  $effect(() =>
    hub.on(["agent_finished"], (data) => {
      const finished = data as AgentFinished;
      const telling = { chime, visible: () => document.visibilityState === "visible", system: systemNotice, toast: notices.notify };
      announce(finished, agentDone.preference, telling, () => void openConversation(chats, notices, finished.thread_id));
    }),
  );
  // A reply, and anything that waits for the user's answer (an approval, a question) as it's asked, in any
  // conversation the user isn't looking at (the page behind, or another conversation in front): the browser's
  // notification, titled with its conversation (or the assistant's name in the inbox; a scheduled job's with the job),
  // opening it (the list for the inbox); a paired device's request to run code here, answered on a chat channel, with
  // the device, opening Plugins.
  const telling = (threadId: string | null | undefined) => replyNotices.on && popupsAllowed() && noticeWanted(threadId, behind(), inView());
  $effect(() =>
    hub.on(["run_finished"], (data) => {
      const run = data as RunFinished;
      if (telling(run.thread_id)) void notify(run.thread_id, replyNotice(run, name.data || "lo9i"));
    }),
  );
  $effect(() =>
    hub.on(["asking"], (data) => {
      const asked = data as Asking;
      if (!telling(asked.thread_id)) return;
      const notice = askingNotice(asked, name.data || "lo9i");
      if (asked.thread_id && !asked.job) void notify(asked.thread_id, notice);
      else systemNotice(notice.title, notice.body, () => openAsked(asked), notice.tag);
    }),
  );

  /** The conversations on screen: those Chat shows (the one shown and any beside it), and a quick panel's while open. */
  function inView(): string[] {
    const current = chats.current?.getSnapshot().threadId;
    const shown = page.url.pathname === OPEN_PAGE && current ? columnsOf(conversationLayout.current, current) : [];
    const quick = quickPanel.open === "text" ? textThreadId.current : quickPanel.open === "voice" ? voiceThreadId.current : null;
    return quick ? [...shown, quick] : shown;
  }
  $effect(() => followPermission(window));

  async function notify(threadId: string, notice: ReplyNotice | null): Promise<void> {
    if (!notice) return;
    const title = await conversationTitle(threadId, notice.title);
    systemNotice(title, notice.body, () => void openConversation(chats, notices, threadId), notice.tag);
  }

  /** A job's conversation, or Plugins for a device's request to run code here, which no conversation asks. */
  function openAsked(asked: Asking): void {
    if (asked.thread_id) void openConversation(chats, notices, asked.thread_id);
    else void goto(resolve("/plugins"));
  }

  async function conversationTitle(threadId: string, fallback: string): Promise<string> {
    if (threadId === chats.inboxId) return fallback;
    try {
      const listed = await daemon.client.conversations.list();
      return listed.find((c) => c.thread_id === threadId)?.title || fallback;
    } catch {
      return fallback;
    }
  }
  $effect(() => hub.on(["failing"], (data) => notices.notify(failingNotice(data as Failing), "warning")));
  $effect(() => hub.on(["signed_out"], (data) => notices.notify(signedOutNotice(data as SignedOut), "warning")));

  // The About you step shows on its own when the app opens, while the profile has no name.
  onMount(() => {
    daemon.client.memory.aboutYou().then(
      (status) => (aboutYouStep.open ||= status.needed),
      (e: unknown) => notices.report(e),
    );
  });

  function onKeydown(e: KeyboardEvent): void {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "b") {
      e.preventDefault();
      sidebar.toggle();
    }
  }
</script>

<svelte:window onkeydown={onKeydown} />

<div class="app-layout" class:collapsed={sidebar.collapsed}>
  <Sidebar name={name.data || "lo9i"} />
  <main class="main">{@render children()}</main>
  <ConnectionBanner name={name.data || "lo9i"} />
  <NotificationsBar />
</div>
<Toasts {notices} />
<KeptKeysDialog />
{#if aboutYouStep.open}<AboutYouDialog onclose={() => (aboutYouStep.open = false)} />{/if}

<style>
  .app-layout {
    --sidebar-rail: 220px;
    display: grid;
    grid-template-columns: calc(var(--sidebar-rail) + 8px) minmax(0, 1fr);
    min-height: 100vh;
    transition: grid-template-columns 0.18s ease;
  }
  .collapsed {
    --sidebar-rail: 64px;
  }
  .main {
    min-width: 0;
    margin-left: 0; /* 16px gap right of the sidebar */
  }
  @media (max-width: 680px) {
    .app-layout {
      --sidebar-rail: 64px;
    }
  }
</style>
