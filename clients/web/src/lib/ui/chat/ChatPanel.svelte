<script lang="ts">
  import { untrack } from "svelte";
  import { goto } from "$app/navigation";
  import { resolve } from "$app/paths";
  import { isAnonymous } from "$lib/chat/anonymous";
  import { draft } from "$lib/chat/draft.svelte";
  import { hiddenAsks } from "$lib/chat/hiddenAsks.svelte";
  import { carriesFiles, droppedFiles } from "$lib/chat/dropped";
  import { putBack, tellAgent, workingIn } from "$lib/chat/agentWork";
  import { queueEntries, type QueueEntry } from "$lib/chat/queue";
  import { ApiError } from "$lib/api/errors";
  import { describe } from "$lib/notices";
  import { agentCommands } from "$lib/chat/commands";
  import { startGetToKnowYou } from "$lib/chat/getToKnowYou";
  import { sentTexts } from "$lib/chat/history";
  import { finalReply, toolRunning } from "$lib/chat/transcript";
  import { isVoice, type ChatController } from "$lib/chat/controller";
  import { external, resource, useDaemon } from "$lib/daemon.svelte";
  import { cards as backgroundCards, type Card } from "$lib/chat/backgroundWork";
  import { attachmentTab, detailTabs, isFile } from "$lib/chat/detailTabs.svelte";
  import { attachedFile } from "$lib/files";
  import { sidePanels } from "$lib/sidePanel.svelte";
  import { suggestedCards, suggestedLoops } from "$lib/homeLoops";
  import { revealedCall } from "$lib/chat/revealedCall.svelte";
  import { t } from "$lib/i18n.svelte";
  import { Player, speaksReply } from "$lib/speech";
  import type { Agent, ApprovalRequired, Decision, FollowUpCheck } from "$lib/api/types";
  import AgentStatus from "./AgentStatus.svelte";
  import BackgroundDetail from "./BackgroundDetail.svelte";
  import ChatFooter from "./ChatFooter.svelte";
  import FolderPicker from "./folder/FolderPicker.svelte";
  import PendingAsk from "./PendingAsk.svelte";
  import PendingCard from "./PendingCard.svelte";
  import Composer from "./Composer.svelte";
  import DetailTabs from "./DetailTabs.svelte";
  import FileTabs from "./FileTabs.svelte";
  import HelpModal from "./HelpModal.svelte";
  import PinnedSkills from "./PinnedSkills.svelte";
  import QueueBar from "./QueueBar.svelte";
  import FollowUpLine from "./FollowUpLine.svelte";
  import RightPanel from "./RightPanel.svelte";
  import WorkingStatus from "./WorkingStatus.svelte";
  import Thread from "./Thread.svelte";
  import ReceivedSheet from "./context/ReceivedSheet.svelte";
  import { messageIdOf } from "$lib/chat/received";
  import type { ChatItem } from "$lib/chat/transcript";
  import VoiceCallPanel from "./VoiceCallPanel.svelte";
  import { VoiceCall, voiceCall } from "$lib/voiceCall.svelte";

  // Commands that open a tab of the settings page.
  const SETTINGS_TABS: Record<string, string> = {
    "/settings": "general",
    "/startup": "general",
    "/websearch": "general",
    "/audio": "audio",
  };

  type Props = {
    /** The open conversation it shows (one side by side); without, the one shown in Chat. */
    chat?: ChatController;
    /** Asks what the inbox asks while /move runs there: one panel of those on the page does. */
    asksMoves?: boolean;
    /** Cmd+F finds in its messages: the panel the user is in, of those on the page. */
    findable?: boolean;
    /** /clear starts a new conversation, and /anon an anonymous one; given, instead of showing it in Chat (a pane shows
     * it in its place). */
    onclear?: (anonymous: boolean) => void;
  };
  let { chat, asksMoves = true, findable = true, onclear }: Props = $props();

  const { client, notices, chats } = useDaemon();
  // The open conversation shown; the sidebar picks it. The page shows this panel only while one is open: when the
  // last one closes, it keeps the one it had until the page takes it away.
  let kept: ChatController | null = null;
  function shown(): ChatController {
    kept = chat ?? chats.current ?? kept;
    if (kept === null) throw new Error("ChatPanel shown with no open conversation");
    return kept;
  }
  const snapshot = external(chats.subscribe, () => shown().getSnapshot());
  // What the inbox asks while /move runs there, which Chat doesn't show.
  const open = external(chats.subscribe, chats.getSnapshot);
  // A snapshot comes with every update of the transcript; what's loaded for the conversation is loaded again only
  // when it's another one.
  const threadId = $derived(snapshot.current.threadId);
  const anonymous = $derived(isAnonymous(threadId));
  // What the conversation's run waits for, else what the inbox asks while /move runs there. Hidden without an answer,
  // it shows as a card above the message box, and the rest of the conversation can be used meanwhile.
  // The call whose approval this conversation's run waits for: its card answers it in place, as the dialog does.
  const waiting = $derived.by(() => {
    const approval = snapshot.current.approval;
    const callId = approval?.request.call_id;
    if (!approval || !callId) return undefined;
    const answer = (decision: Decision) => {
      hiddenAsks.show(approval.interrupt_id);
      shown().answer(decision);
    };
    return { callId, tainted: !!approval.request.tainted, answer };
  });
  const asked = $derived.by((): { approval: ApprovalRequired; answer: (d: Decision) => void } | null => {
    if (snapshot.current.approval) return { approval: snapshot.current.approval, answer: (d) => shown().answer(d) };
    if (asksMoves && open.current.moving) return { approval: open.current.moving, answer: (d) => chats.answerMove(d) };
    return null;
  });
  const name = resource((c) => c.identity.name(), ["settings"]);
  const speech = resource((c) => c.speech.settings(), ["settings"]);
  // The open loops, offered on a new conversation's empty page; a `proactive` event says they changed.
  const loops = resource((c) => c.proactive.get(), ["proactive"]);
  const todos = $derived(suggestedLoops(loops.data?.loops ?? []));
  // Home's other cards as last built (reading them starts no refresh); a `home` event says one changed.
  const home = resource((c) => c.home.get(), ["home"]);
  const homeCards = $derived(suggestedCards(home.data));
  const pinned = resource((c) => c.conversations.pinned(threadId), ["pinned_skills"]);
  // The checks the assistant scheduled for itself here (the follow_up tool), shown until they run.
  const followUps = resource((c) => c.conversations.followUps(threadId), ["follow_up_checks"]);
  // Plugins can bring agents a conversation is handed to (/claude); the one this conversation is with.
  const agents = resource((c) => c.conversations.agents(), ["mcp"]);
  const handoff = resource((c) => c.conversations.agent(threadId), ["handoffs"]);
  // Its stats and how full its context is, for the status line: the agent's context while it's handed to one, as the
  // agent last said, while it works too. The last conversation's stay until this one's arrive; not shown meanwhile.
  const loadedStats = resource((c) => c.conversations.stats(threadId), ["run_finished", "handoffs", "agent_context"]);
  const stats = $derived(loadedStats.data && !loadedStats.error && loadedStats.data.thread_id === threadId ? loadedStats.data : null);
  const fuel = $derived(
    stats && {
      tokens: stats.context_tokens,
      limit: stats.context_limit,
      heading: stats.context_agent ? t("fuel.agentContext", { agent: stats.context_agent }) : t("fuel.context"),
      note: stats.context_agent ? t("fuel.agentNote") : t("fuel.note"),
    },
  );
  // The coding agents working here: the one it's handed to shows by its name, the others apart.
  const running = resource((c) => c.tasks.running(), ["agent_task_progress", "agent_task_reports", "background_ended", "tasks_beside"]);
  const working = $derived(workingIn(running.data ?? [], threadId, handoff.data?.name ?? null));
  const extra = $derived(agentCommands(agents.data ?? []));
  // The subagents its coding agents sent off themselves (Claude Code's Agent tool), found in their tasks' steps; loaded
  // with the conversation they're of, as its sessions are.
  const agentSubagents = resource(
    async (c) => ({ threadId, found: await c.tasks.subagents(threadId) }),
    ["tasks_beside", "agent_task_step"],
  );
  const fromAgents = $derived(agentSubagents.data?.threadId === threadId ? agentSubagents.data.found : []);
  // The coding sessions it started, for the one whose tab shows; the conversation stays the assistant's.
  const tasks = resource(async (c) => ({ threadId, sessions: await c.tasks.sessions(threadId) }), ["tasks_beside", "agent_task_context"]);
  const taskSessions = $derived(tasks.data?.threadId === threadId ? tasks.data.sessions : []);
  // All it has in the background: its subagents, its coding sessions, its plugins' work and its scheduled checks. Loaded
  // with the conversation it's of, so another's never shows, or reads as new, here.
  const background = resource(
    async (c) => ({ threadId, items: await c.conversations.backgroundWork(threadId) }),
    ["subagents", "tasks_beside", "agent_task_step", "background_work", "follow_up_checks"],
  );
  const inBackground = $derived(background.data?.threadId === threadId ? background.data.items : []);
  const cards = $derived(backgroundCards(inBackground, fromAgents, taskSessions));
  // With no room beside the chat for the side panel, it sits above it.
  const STACKED_BELOW = 600;
  let rowWidth = $state(0);
  const stacked = $derived(rowWidth > 0 && rowWidth < STACKED_BELOW);
  // The items and files open as tabs beside the chat, each item as it is now, and the one shown in the chat's place.
  const tabs = $derived(detailTabs.of(threadId));
  const openCards = $derived(tabs.open.map((kept) => cards.find((c) => c.key === kept.key) ?? kept));
  const detail = $derived(openCards.find((c) => c.key === tabs.shown) ?? null);
  const openFiles = $derived(tabs.open.filter(isFile));
  let fileTabs = $state<FileTabs>();
  let side = $state<RightPanel>();

  /** A file with edits not saved asks first. */
  function closeTab(key: string): void {
    if (openFiles.some((file) => file.key === key)) fileTabs?.close(key);
    else detailTabs.close(threadId, key);
  }

  /** Shows the card's detail beside the chat; a coding agent's own subagent's is its session's, at the call that started
   * it. */
  function openCard(card: Card): void {
    const within = card.within;
    const session = within && cards.find((c) => c.kind === "coding_task" && c.id === within.sessionId);
    if (within && !session) return notices.notify(t("tasks.gone"), "info");
    if (within) revealedCall.ask(threadId, within.sessionId, within.callId);
    else revealedCall.clear();
    detailTabs.open(threadId, session ?? card);
  }
  const player = new Player();
  // Live voice calls (core/voice/), which need an OpenAI key: this tab's call, when it's in this conversation.
  const voiceCalls = resource((c) => c.voiceCalls.settings(), ["settings"]);
  const callHere = $derived(voiceCall.threadId === threadId);
  const callOn = $derived(callHere && voiceCall.state !== "idle");
  // The call button was pressed with no key set: the panel says where to add one.
  let needsKey = $state(false);
  let help = $state(false);
  // A message of the user's shown as the model received it, in a sheet beside the chat.
  // Raw: the item as the chat shows it, not a proxy of it.
  let receiving = $state.raw<Extract<ChatItem, { kind: "user" }> | null>(null);
  async function receivedOf(item: Extract<ChatItem, { kind: "user" }>) {
    const id = threadId;
    const history = item.messageId ? [] : await client.conversations.messages(id);
    const messageId = messageIdOf(snapshot.current.transcript.items, item, history);
    return messageId ? client.conversations.received(id, messageId) : null;
  }
  /** Opens a file of a message of the user's in its tab. What was sent to an agent at work has no message of its own to
   * say which file it was: it's found by its name, and picked in Attachments when several have it. */
  async function openAttached(item: Extract<ChatItem, { kind: "user" }>, index: number): Promise<void> {
    const id = threadId;
    try {
      const [message, listed] = await Promise.all([receivedOf(item), client.files.ofConversation(id)]);
      const named = listed.filter((f) => !f.tool && f.name === item.files[index]);
      const file = message ? attachedFile(item.files, index, message.files ?? [], listed) : named.length === 1 ? named[0] : null;
      if (file) return detailTabs.open(id, attachmentTab(file));
      if (message) return notices.notify(t("attachment.gone"), "info");
      if (!named.length) return notices.notify(t("context.notSaved"), "info");
      sidePanels.show(id, "attachments");
      notices.notify(t("attachment.several", { name: item.files[index] }), "info");
    } catch (e) {
      notices.report(e);
    }
  }
  // Another conversation shown here: the sheet was about a message of the one before.
  $effect(() => {
    void threadId;
    untrack(() => (receiving = null));
  });
  // The agent /claude alone picks a folder for.
  let picking = $state<Agent | null>(null);
  // Drags enter and leave every element they pass over; the chat is under a drag while this is above 0.
  let dragging = $state(0);
  const streaming = $derived(snapshot.current.transcript.streaming !== null);
  // The agent the conversation is handed to is working on its last message: what's typed goes to it meanwhile.
  const agentWorking = $derived(!!handoff.data && (snapshot.current.busy || snapshot.current.mirroring));

  // Each conversation keeps its own unsent text and files.
  const box = $derived(draft.of(threadId));

  /** Sends, then reads the answer aloud when Settings → Audio says so. */
  async function send(text: string, files: File[]): Promise<void> {
    player.stop();
    const chat = shown();
    await chat.send(text, files);
    await speak(chat, files);
  }

  /** Reads `chat`'s answer to a message with `files` aloud when Settings → Audio says so. */
  async function speak(chat: ChatController, files: File[]): Promise<void> {
    const reply = finalReply(chat.getSnapshot().transcript);
    if (!reply || !speaksReply(speech.data?.spoken_replies, files.some(isVoice))) return;
    try {
      await player.speak(reply, (part) => client.speech.speak(part));
    } catch (e) {
      notices.report(e);
    }
  }

  /** Starts a call here, or hangs up the one on here. Without a key, says where to add one. */
  async function pressCall(): Promise<void> {
    if (callOn) return void voiceCall.stop(client.voiceCalls);
    needsKey = !voiceCalls.data?.key_source;
    if (needsKey) return;
    if (!VoiceCall.supported()) return notices.notify(t("voiceCall.unsupported"), "warning");
    player.stop();
    await voiceCall.start(client.voiceCalls, threadId);
  }

  // Messages written while a reply runs wait in the conversation's queue, each going out when the one before
  // finishes; so do the ones the inbox sends on to it meanwhile.
  function enqueue(text: string, files: File[]): void {
    shown().queue(text, files, (chat) => speak(chat, files));
  }
  // The queue above the message box: what the agent hasn't got to, then what waits here for the reply to end.
  const queue = $derived(queueEntries(snapshot.current.transcript.waiting, snapshot.current.queued));

  /** Changes a queued message before it's read. One read meanwhile is in the chat already: the queue no longer has
   * it, and the user hears why nothing changed. */
  async function editQueued(entry: QueueEntry, text: string): Promise<void> {
    if ("agent" in entry) return tellQueued(() => client.conversations.editAgentMessage(threadId, entry.agent, text));
    if (!shown().editQueued(entry.queued, text)) notices.notify(t("queue.sentAlready"), "info");
  }

  async function cancelFollowUp(check: FollowUpCheck): Promise<void> {
    try {
      await client.conversations.cancelFollowUp(threadId, check.id);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) notices.notify(describe(error), "info");
      else notices.report(error);
    }
    followUps.reload();
  }

  // Shown here, the conversation isn't unread: on opening it, and when a reply ends while it shows (an automatic check).
  const idle = $derived(!(snapshot.current.busy || snapshot.current.mirroring));
  $effect(() => {
    if (threadId && idle) void client.conversations.markRead(threadId).catch(() => {});
  });

  async function removeQueued(entry: QueueEntry): Promise<void> {
    if ("agent" in entry) return tellQueued(() => client.conversations.withdrawAgentMessage(threadId, entry.agent));
    if (!shown().unqueue(entry.queued)) notices.notify(t("queue.sentAlready"), "info");
  }

  /** The daemon answers 409 when the agent got to the message first (its UserTaken event moves it to the chat). */
  async function tellQueued(call: () => Promise<void>): Promise<void> {
    try {
      await call();
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) notices.notify(describe(error), "info");
      else notices.report(error);
    }
  }

  /** Passes a message and its files on to the working agent. What it can't take now waits in the conversation's queue,
   * shown there, and goes to it once the run ends; what couldn't be sent goes back in the box. */
  async function steer(text: string, files: File[]): Promise<void> {
    const told = await tellAgent(() => client.conversations.messageAgent(threadId, text, files), notices);
    if (told === "later") enqueue(text, files);
    else if (told === "failed") putBack(box, text, files);
  }

  function dragenter(e: DragEvent): void {
    if (!carriesFiles(e.dataTransfer)) return;
    e.preventDefault();
    dragging += 1;
  }

  function dragover(e: DragEvent): void {
    if (!carriesFiles(e.dataTransfer)) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
  }

  function drop(e: DragEvent): void {
    dragging = 0;
    if (!e.dataTransfer || !carriesFiles(e.dataTransfer)) return;
    e.preventDefault();
    const { files, folders } = droppedFiles(e.dataTransfer);
    box.files = [...box.files, ...files];
    if (folders) notices.notify(t("chat.noFolders"), "warning");
  }

  async function rename(value: string): Promise<void> {
    if (!value) return notices.notify(t("chat.usage", { usage: "/name <name>" }), "warning");
    try {
      notices.notify(t("chat.renamed", { name: await client.identity.rename(value) }));
    } catch (e) {
      notices.report(e);
    }
  }

  async function pin(skill: string): Promise<void> {
    if (!skill) return notices.notify(t("chat.usage", { usage: "/pin <skill>" }), "warning");
    try {
      await client.conversations.pin(threadId, skill);
      notices.notify(t("chat.pinned", { skill }));
    } catch (e) {
      notices.report(e);
    }
  }

  async function unpin(skill: string): Promise<void> {
    if (!skill) return notices.notify(t("chat.usage", { usage: "/unpin <skill>" }), "warning");
    try {
      await client.conversations.unpin(threadId, skill);
      notices.notify(t("chat.unpinned", { skill }));
    } catch (e) {
      notices.report(e);
    }
  }

  /** `/claude <folder>` hands the conversation to the agent, `/claude off` back; alone it picks the folder. */
  async function agentCommand(name: string, arg: string): Promise<void> {
    const agent = (agents.data ?? []).find((a) => `/${a.command}` === name);
    if (!agent) return;
    if (arg === "off") {
      try {
        await client.conversations.takeBack(threadId);
        notices.notify(t("chat.takenBack"));
      } catch (e) {
        notices.report(e);
      }
    } else if (arg) {
      await handTo(agent, arg);
    } else {
      picking = agent;
    }
  }

  async function handTo(agent: Agent, folder: string): Promise<void> {
    try {
      const to = await client.conversations.handTo(threadId, agent.command, folder);
      notices.notify(t("chat.handedTo", { agent: to.name, folder: to.folder, command: agent.command }));
    } catch (e) {
      notices.report(e);
    }
  }

  function picked(folder: string | null): void {
    const agent = picking;
    picking = null;
    if (agent && folder) void handTo(agent, folder);
  }

  function startNew(anonymous: boolean): unknown {
    return onclear ? onclear(anonymous) : chats.startNew(anonymous);
  }

  function command(name: string, arg: string): void {
    if (extra.some((c) => c.name === name)) {
      void agentCommand(name, arg);
      return;
    }
    if (name in SETTINGS_TABS) {
      void goto(`${resolve("/settings")}?tab=${SETTINGS_TABS[name]}`);
      return;
    }
    switch (name) {
      case "/clear":
        return void startNew(false);
      case "/anon":
        return void startNew(true);
      case "/close":
        return void chats.closeChat(shown());
      case "/notifications":
        return void goto(resolve("/notifications"));
      case "/move":
        return void chats.move("");
      case "/conversations":
        return void goto(resolve("/conversations"));
      case "/sessions":
        return void goto(`${resolve("/settings")}?tab=clients`);
      case "/jobs":
        return void goto(resolve("/jobs"));
      case "/plugins":
        return void goto(resolve("/plugins"));
      case "/mcp":
        return void goto(resolve("/mcp"));
      case "/skills":
        return void goto(resolve("/skills"));
      case "/import-skills":
        return void goto(`${resolve("/skills")}#import`);
      case "/usage":
        return void goto(`${resolve("/settings")}?tab=usage`);
      case "/profile":
        return void goto(resolve("/memory"));
      case "/name":
        return void rename(arg);
      case "/pin":
        return void pin(arg);
      case "/unpin":
        return void unpin(arg);
      case "/get-to-know-me":
        return void startGetToKnowYou(chats);
      case "/help":
        help = true;
        return;
      default:
        notices.notify(t("chat.unknownCommand", { name }), "warning");
    }
  }
</script>

<!-- A file dropped beside the chat would make the browser open it, leaving the app. -->
<svelte:window
  ondragover={(e) => carriesFiles(e.dataTransfer) && e.preventDefault()}
  ondrop={(e) => carriesFiles(e.dataTransfer) && e.preventDefault()}
/>

<div class="row" class:stacked bind:clientWidth={rowWidth}>
  <div class="chat surface--glass">
    {#if openCards.length}
      <DetailTabs
        cards={openCards}
        shown={detail?.key ?? null}
        actions={fileTabs?.actions()}
        onshow={(key) => detailTabs.show(threadId, key)}
        onclose={closeTab}
      />
    {/if}
    <div class="center">
      <!-- Under a detail it stays as it was: its place, what's being written, a call. -->
      <section
        class="talk"
        class:behind={detail !== null}
        class:dragging={dragging > 0}
        aria-label={t("chat.conversation")}
        ondragenter={dragenter}
        ondragover={dragover}
        ondragleave={() => (dragging = Math.max(0, dragging - 1))}
        ondrop={drop}
      >
        <Thread
          items={snapshot.current.transcript.items}
          thinking={(snapshot.current.busy || snapshot.current.mirroring) && !streaming && !toolRunning(snapshot.current.transcript)}
          name={name.data || t("chat.theAssistant")}
          onsuggest={(text) => (box.text = text)}
          {anonymous}
          {todos}
          cards={homeCards}
          ontododone={(id) => client.proactive.closeLoop(id, "done").catch(notices.report)}
          onchoose={snapshot.current.busy || snapshot.current.mirroring ? undefined : (choice) => send(choice, [])}
          loadCall={(callId) => client.conversations.toolCall(threadId, callId)}
          loadStep={(callId, index) => client.conversations.toolCallStep(threadId, callId, index)}
          onreceived={(item) => (receiving = item)}
          onfile={openAttached}
          findable={findable && detail === null}
          {waiting}
        />
        {#if receiving}
          {@const item = receiving}
          {#key item.id}
            <ReceivedSheet load={() => receivedOf(item)} onclose={() => (receiving = null)} />
          {/key}
        {/if}
        <PinnedSkills skills={pinned.data ?? []} onunpin={unpin} />
        {#if asked && hiddenAsks.has(asked.approval.interrupt_id)}
          {@const id = asked.approval.interrupt_id}
          <div class="asked"><PendingCard approval={asked.approval} onopen={() => hiddenAsks.show(id)} /></div>
        {/if}
        {#if needsKey || callHere}
          <VoiceCallPanel
            call={voiceCall}
            name={name.data || t("chat.theAssistant")}
            {needsKey}
            onhangup={() => voiceCall.stop(client.voiceCalls)}
            onclose={() => {
              needsKey = false;
              voiceCall.error = "";
            }}
          />
        {/if}
        <FollowUpLine checks={followUps.data ?? []} oncancel={cancelFollowUp} />
        <QueueBar entries={queue} onedit={editQueued} onremove={removeQueued} />
        <Composer
          bind:text={box.text}
          bind:files={box.files}
          sent={sentTexts(snapshot.current.transcript.items)}
          busy={snapshot.current.busy}
          running={snapshot.current.busy || snapshot.current.mirroring}
          onsend={send}
          onqueue={enqueue}
          onstop={() => shown().stop()}
          oncommand={command}
          {extra}
          steering={agentWorking && handoff.data ? { agent: handoff.data.name, onsteer: steer } : null}
          handedOff={!!handoff.data}
          call={{ on: callOn, ready: !!voiceCalls.data?.key_source, onpress: pressCall }}
        />
        <ChatFooter
          {stats}
          model={{ pick: { threadId, running: snapshot.current.busy || snapshot.current.mirroring } }}
          agent={handoff.data ? handedTo : undefined}
          {fuel}
        >
          <!-- Its own coding tasks are listed in the side panel. -->
          <WorkingStatus tasks={taskSessions.length ? [] : working.others} />
        </ChatFooter>
        {#if dragging > 0}<div class="drop-hint" aria-hidden="true">{t("chat.dropHint")}</div>{/if}
      </section>
      {#key threadId}
        <FileTabs bind:this={fileTabs} {threadId} files={openFiles} shown={detail?.key ?? null} onchanged={() => side?.refreshFiles()} />
      {/key}
      {#if detail && !isFile(detail)}
        {@const card = detail}
        <BackgroundDetail {threadId} {card} sessions={tasks.data?.threadId === threadId ? taskSessions : null} />
      {/if}
    </div>
  </div>
  {#key threadId}
    <RightPanel
      bind:this={side}
      {threadId}
      {cards}
      loading={background.data?.threadId !== threadId}
      shown={detail?.key ?? null}
      handoff={handoff.data ?? null}
      tab={sidePanels.tab(threadId)}
      {stacked}
      ontab={(tab) => sidePanels.show(threadId, tab)}
      onopen={openCard}
      onfile={(file) => detailTabs.open(threadId, file)}
      onrefresh={() => fileTabs?.refresh()}
      onremoved={(card) => detailTabs.close(threadId, card.key)}
    />
  {/key}
</div>

{#snippet handedTo()}
  {#if handoff.data}
    <AgentStatus handoff={handoff.data} since={working.handed?.started_at ?? null} />
  {/if}
{/snippet}

{#if asked}<PendingAsk approval={asked.approval} onanswer={asked.answer} />{/if}
{#if help}<HelpModal onclose={() => (help = false)} {extra} />{/if}
{#if picking}
  <FolderPicker title={t("folders.title", { agent: picking.name })} start={handoff.data?.folder ?? null} quick onpick={picked} />
{/if}

<style>
  /* The chat, or a background item's detail or a file in its place, and beside it the side panel, after a divider that drags it
   wider or narrower (PanelDivider). */
  .row {
    position: relative;
    display: flex;
    gap: 12px;
    height: 100%;
    min-height: 0;
  }
  .row.stacked {
    flex-direction: column;
  }
  .chat {
    position: relative;
    display: flex;
    flex-direction: column;
    flex: 1;
    /* The panel beside it gives way first; in a pane narrower than that, it takes the whole of it. */
    min-width: min(320px, 100%);
    min-height: 0;
    height: 100%;
  }
  .center {
    position: relative;
    display: flex;
    flex: 1;
    min-height: 0;
  }
  .talk {
    position: relative;
    display: flex;
    flex-direction: column;
    flex: 1;
    min-width: 0;
    min-height: 0;
  }
  .talk.behind {
    visibility: hidden;
  }
  .drop-hint {
    position: absolute;
    inset: 8px;
    display: grid;
    place-items: center;
    border: 2px dashed color-mix(in srgb, var(--color-accent) 60%, transparent);
    border-radius: var(--radius-lg, 16px);
    background: color-mix(in srgb, var(--color-accent) 8%, transparent);
    font-weight: 600;
    pointer-events: none;
  }
  .asked {
    padding: 0 16px 8px;
  }
</style>
