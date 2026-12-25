<script lang="ts">
  import { untrack } from "svelte";
  import type { TaskSession, TaskSessionDetails, TaskStepTaken } from "$lib/api/types";
  import { shownItems, withStep, working } from "$lib/chat/codingTasks";
  import { carriesFiles, droppedFiles } from "$lib/chat/dropped";
  import { revealedCall } from "$lib/chat/revealedCall.svelte";
  import { Resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { clock } from "$lib/clock.svelte";
  import { duration } from "$lib/duration";
  import ChatFooter from "../ChatFooter.svelte";
  import Composer from "../Composer.svelte";
  import Thread from "../Thread.svelte";

  // One coding session beside its conversation: the agent's work as the conversation's messages show (what it was
  // asked, what it says and thinks, its tool calls, the messages the user sent it, how each task ended), kept current
  // from the steps each `agent_task_step` event brings, and the conversation's own message box (Composer) to write to the
  // agent, files pasted, dropped or attached included, which it gets by where they're saved: between its steps while it
  // works, else as its next task in the same session (its card in the side panel stops or removes it). Under the box, its
  // status line, the conversation's (ChatFooter): its tasks' stats and how long it's been at it, the model its worker
  // says, how full the agent's context is (a dash until it says). A voice message goes too: the daemon transcribes it
  // and the agent gets what it said.
  type Props = { threadId: string; session: TaskSession };
  let { threadId, session }: Props = $props();
  const { client, hub, notices } = useDaemon();
  const time = clock();
  // One load on its way at a time, once more after it when something changed meanwhile: with several agents busy, the
  // events that ask for one come faster than a session's work loads, and a load each would never catch up.
  const loaded = new Resource<TaskSessionDetails>(() => client.tasks.session(threadId, session.id));
  const details = $derived(loaded.data ?? null);
  const error = $derived(loaded.error ?? "");
  // Its status alone, not the session: the list beside it is loaded again on every change of any session, each time
  // as new objects.
  const status = $derived(session.status);
  let text = $state("");
  let files = $state<File[]>([]);
  let sending = $state(false);
  const busy = $derived(working(session));
  const items = $derived(details ? shownItems(details, session.name) : []);
  // Its dots while it works, but not under a call already showing its own.
  const last = $derived(items.at(-1));
  const thinking = $derived(busy && !(last?.kind === "tool" && last.state === "running"));
  const ended = $derived(busy ? "" : (details?.turns.at(-1)?.finished_at ?? ""));

  // Again when its status changes: how its task ended comes with it.
  $effect(() => {
    void status;
    untrack(() => loaded.refresh());
  });

  $effect(() => {
    const stopSteps = hub.on(["agent_task_step"], (data) => {
      const taken = data as TaskStepTaken;
      if (taken.thread_id !== threadId || taken.session_id !== session.id || !loaded.data) return;
      const next = withStep(loaded.data, taken.task_id, taken.index, taken.step);
      if (next) loaded.data = next;
      else loaded.refresh();
    });
    const stopChanges = hub.on(["tasks_beside"], () => loaded.refresh());
    const stopReconnect = hub.onReconnect(() => loaded.refresh());
    return () => {
      stopSteps();
      stopChanges();
      stopReconnect();
    };
  });

  async function send(message: string, attached: File[]): Promise<void> {
    if (sending) return;
    sending = true;
    try {
      const sent = await client.tasks.message(threadId, session.id, message, attached);
      if (sent === "later") notices.notify(t("tasks.later", { agent: session.name }), "info");
      loaded.refresh();
    } catch (e) {
      // The box was emptied as it was sent: it gets back what didn't go, unless something was written meanwhile.
      if (!text && files.length === 0) [text, files] = [message, attached];
      notices.report(e);
    } finally {
      sending = false;
    }
  }

  function drop(e: DragEvent): void {
    if (!e.dataTransfer || !carriesFiles(e.dataTransfer)) return;
    e.preventDefault();
    const dropped = droppedFiles(e.dataTransfer);
    files = [...files, ...dropped.files];
    if (dropped.folders) notices.notify(t("chat.noFolders"), "warning");
  }
</script>

<section class="session" aria-label={session.title} ondragover={(e) => carriesFiles(e.dataTransfer) && e.preventDefault()} ondrop={drop}>
  {#if error}
    <p class="note error-text">{error}</p>
  {:else if !details}
    <p class="note text-caption">{t("common.loading")}</p>
  {:else}
    <div class="work">
      <Thread {items} {thinking} name={session.name} onsuggest={() => {}} reveal={revealedCall.of(threadId, session.id)} />
    </div>
  {/if}
  <Composer
    busy={sending}
    running={false}
    commands={false}
    autofocus={false}
    placeholder={t("tasks.placeholder", { agent: session.name })}
    bind:text
    bind:files
    onsend={send}
    onstop={() => {}}
    oncommand={() => {}}
  />
  <ChatFooter
    stats={session}
    elapsed={duration(session.started_at, ended || time.now)}
    model={session.model ? { name: session.model, title: t("tasks.modelHint", { agent: session.name }) } : null}
    fuel={{
      tokens: session.context_tokens,
      limit: session.context_limit,
      heading: t("fuel.agentContext", { agent: session.name }),
      note: t("fuel.agentNote"),
    }}
  />
</section>

<style>
  .session {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-width: 0;
    min-height: 0;
  }
  .work {
    display: flex;
    flex: 1;
    min-height: 0;
  }
  .note {
    flex: 1;
    margin: 0;
    padding: 8px;
  }
</style>
