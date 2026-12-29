<script lang="ts">
  import AudioLines from "@lucide/svelte/icons/audio-lines";
  import Bell from "@lucide/svelte/icons/bell";
  import Brain from "@lucide/svelte/icons/brain";
  import Check from "@lucide/svelte/icons/check";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import CircleCheck from "@lucide/svelte/icons/circle-check";
  import ClipboardList from "@lucide/svelte/icons/clipboard-list";
  import Copy from "@lucide/svelte/icons/copy";
  import Cpu from "@lucide/svelte/icons/cpu";
  import Forward from "@lucide/svelte/icons/forward";
  import Hourglass from "@lucide/svelte/icons/hourglass";
  import Inbox from "@lucide/svelte/icons/inbox";
  import Info from "@lucide/svelte/icons/info";
  import Paperclip from "@lucide/svelte/icons/paperclip";
  import Sparkles from "@lucide/svelte/icons/sparkles";
  import TriangleAlert from "@lucide/svelte/icons/triangle-alert";
  import Wrench from "@lucide/svelte/icons/wrench";
  import { tick, type Snippet } from "svelte";
  import type { Decision, ShownCall } from "$lib/api/types";
  import { callTime, messageTime } from "$lib/chat/callTime";
  import { wasReceived } from "$lib/chat/received";
  import { answerable } from "$lib/chat/choices";
  import { isFindKey, onMac } from "$lib/chat/find";
  import {
    inlineArg,
    pinnable,
    withWhole,
    withWholeStep,
    type CallPart,
    type ChatItem,
    type ToolStep,
    type UserNote,
  } from "$lib/chat/transcript";
  import { WholeCalls } from "$lib/chat/wholeCalls.svelte";
  import { t, type Key } from "$lib/i18n.svelte";
  import { markdown } from "$lib/markdown";
  import { briefTitle } from "$lib/pages";
  import Markdown from "$lib/ui/Markdown.svelte";
  import FindBar from "./FindBar.svelte";
  import SubagentStatus from "./SubagentStatus.svelte";

  type Props = {
    items: ChatItem[];
    thinking: boolean;
    name: string;
    onsuggest: (text: string) => void;
    /** An anonymous conversation: empty, it says what that means, and suggests nothing the assistant knows. */
    anonymous?: boolean;
    /** The user's open loops to suggest working on instead of the fixed suggestions, when there are any. */
    todos?: { id: string; text: string }[];
    /** Marks one of `todos` done, by its id. */
    ontododone?: (id: string) => void;
    /** The first item of each of Home's other cards (Calendar, Expenses...), suggested after the todos. */
    cards?: { card: string; text: string }[];
    /** Moves a message the inbox sent on (its record's `dispatchId`) to another conversation; only in the inbox. */
    onmove?: (dispatchId: string) => void;
    /** Sends one of the last reply's answer buttons as the user's message. Given only while nothing runs, so the
     * buttons show only then, and a message the user writes instead takes them away. */
    onchoose?: (choice: string) => void;
    /** Loads a tool call from history in full when it's opened; its card shows only its start until then. */
    loadCall?: (callId: string) => Promise<ShownCall>;
    /** Loads a step inside a call from history (a delegate call's, a handed-off agent's) in full when it's opened. */
    loadStep?: (callId: string, index: number) => Promise<ShownCall>;
    /** Shows a message of the user's as the model received it; without, there's no way to. */
    onreceived?: (item: Extract<ChatItem, { kind: "user" }>) => void;
    /** Opens the file at `index` in a message of the user's; without, files are only named. */
    onfile?: (item: Extract<ChatItem, { kind: "user" }>, index: number) => void;
    /** Shown after the last message. */
    end?: Snippet;
    /** Keep the newest message in view as content arrives, and the user's message the content at the top answers
     * pinned there (the live chat). A preview reads from the top. */
    follow?: boolean;
    /** Cmd+F (Ctrl+F) finds in the messages instead of the browser: on a conversation's page, not in a preview. */
    findable?: boolean;
    /** A tool call to open and scroll to, by its `callId`, once it's there; each new `seq` does it again. */
    reveal?: { callId: string; seq: number };
    /** The call whose approval the run waits for (`callId`, the request's `call_id`): its card says so and answers it
     * in place, as the approval's dialog does; `tainted` leaves out Approve for session, as the dialog does. */
    waiting?: { callId: string; tainted: boolean; answer: (decision: Decision) => void };
  };
  let {
    items,
    thinking,
    name,
    onsuggest,
    anonymous = false,
    todos = [],
    ontododone,
    cards = [],
    onmove,
    onchoose,
    loadCall,
    loadStep,
    onreceived,
    onfile,
    end,
    follow = true,
    findable = false,
    reveal,
    waiting,
  }: Props = $props();
  const wholes = new WholeCalls();

  const SUGGESTIONS: Key[] = ["thread.suggestMemory", "thread.suggestNews", "thread.suggestSearch"];
  // The messages a handed-off agent hadn't got to, sent to it again.
  const USER_NOTES: Record<UserNote, Key> = {
    resent: "thread.resent",
    waiting: "thread.waitingForAgent",
    untaken: "thread.untaken",
    later: "thread.later",
  };
  // A live voice call's messages (core/voice/); a run of the voice's request shows live with its channel.
  const CALL_PARTS: Record<CallPart, Key> = { said: "voiceCall.said", asked: "voiceCall.asked" };

  /** When a message was written, as the CSS string its bubble draws in its corner; none when that isn't known. */
  function stampOf(at: string | undefined): string | undefined {
    const time = messageTime(at);
    return time ? JSON.stringify(time.shown) : undefined;
  }
  const VOICE_CHANNEL = "voice";

  function awaits(step: ToolStep): boolean {
    return !!waiting && !!step.callId && step.callId === waiting.callId;
  }

  let scroller = $state<HTMLElement>();
  let height = $state(0);
  // A panel beside it dragged wider or narrower wraps its lines again: a reader at the bottom stays there.
  let width = $state(0);
  let atBottom = true;
  // Scrolled up from the newest message, far enough that the live chat offers to go back down.
  let away = $state(false);
  let copied = $state<number | null>(null);
  let finding = $state(false);
  let findBar = $state<ReturnType<typeof FindBar>>();
  // Where the copy of the user's message sits, from the thread's top (`.asked`'s top).
  const PINNED_TOP = 8;
  // The last user message whose start has scrolled up past where its copy sits: what's at the top answers it, so
  // its copy shows there, as an editor's sticky scroll shows the function being read. Only what the user wrote (a
  // `.row.user`); a task the assistant wrote for its agent never is.
  let askedId = $state<number | null>(null);
  const asked = $derived(items.filter(pinnable).find((item) => item.id === askedId));

  function below(el: HTMLElement): number {
    return el.scrollHeight - el.scrollTop - el.clientHeight;
  }

  // The last reveal done, so new content doesn't scroll back to it.
  let revealed = 0;
  $effect(() => {
    void items;
    const asked = reveal;
    if (!asked || asked.seq === revealed || !scroller) return;
    const call = [...scroller.querySelectorAll<HTMLDetailsElement>("details[data-call-id]")].find((d) => d.dataset.callId === asked.callId);
    if (!call) return;
    revealed = asked.seq;
    call.open = true;
    void tick().then(() => call.scrollIntoView({ block: "start", behavior: "smooth" }));
  });

  // Follow new content only when the reader is already at the bottom.
  $effect.pre(() => {
    void items;
    void thinking;
    const el = scroller;
    if (el) atBottom = below(el) < 80;
  });
  $effect(() => {
    void items;
    void thinking;
    void height;
    void width;
    if (follow && scroller && atBottom) scroller.scrollTop = scroller.scrollHeight;
    measure();
  });

  // Where the reader is, for when the thread's size changes without new content (no scroll comes then).
  function scrolled(): void {
    if (scroller) atBottom = below(scroller) < 80;
    measure();
  }

  function measure(): void {
    if (scroller) away = below(scroller) > 100;
    askedId = follow && scroller ? scrolledPast(scroller) : null;
  }

  function scrolledPast(el: HTMLElement): number | null {
    const line = el.getBoundingClientRect().top + PINNED_TOP;
    const rows = el.querySelectorAll<HTMLElement>(".row.user");
    for (let i = rows.length - 1; i >= 0; i--) {
      if (rows[i].getBoundingClientRect().top < line) return Number(rows[i].dataset.id);
    }
    return null;
  }

  // To the message's start, just under its copy, so the copy covers it and the rest reads on below.
  function toAsked(): void {
    const row = scroller?.querySelector(`.row.user[data-id="${askedId}"]`);
    if (!scroller || !row) return;
    const offset = row.getBoundingClientRect().top - scroller.getBoundingClientRect().top - PINNED_TOP + 1;
    scroller.scrollBy({ top: offset, behavior: "smooth" });
  }

  function toBottom(): void {
    scroller?.scrollTo({ top: scroller.scrollHeight, behavior: "smooth" });
  }

  function keydown(e: KeyboardEvent): void {
    if (!findable || !isFindKey(e, onMac(navigator.platform))) return;
    e.preventDefault();
    finding = true;
    // Opened by this press, the bar isn't there yet; pressed again, its text is selected to type anew.
    void tick().then(() => findBar?.focus());
  }

  async function copy(id: number, text: string): Promise<void> {
    await navigator.clipboard.writeText(text);
    copied = id;
    setTimeout(() => (copied = copied === id ? null : copied), 1500);
  }
</script>

<!-- A call waiting for the user's approval says so instead of running; one the user rejected says so, in red. -->
{#snippet callState(step: ToolStep)}
  {#if step.state === "running" && awaits(step)}
    <span class="awaiting">{t("thread.awaitingApproval")}</span>
  {:else if step.state === "running"}
    <span class="dots"><i></i><i></i><i></i></span>
  {/if}
  {#if step.state === "cancelled"}<span class="stopped">{t("thread.stoppedTag")}</span>{/if}
  {#if step.denied}<span class="denied">{t("thread.denied")}</span>{/if}
{/snippet}

<!-- Answers the approval the call waits for in place, through the same answer as its dialog. -->
{#snippet approveHere(step: ToolStep)}
  {#if waiting && step.state === "running" && awaits(step)}
    {@const answer = waiting.answer}
    <div class="approve-here" role="group" aria-label={t("thread.awaitingApproval")}>
      <button class="btn btn--ghost btn--sm" onclick={() => answer({ approved: false, reason: null })}>{t("thread.deny")}</button>
      {#if !waiting.tainted}
        <button class="btn btn--neutral btn--sm" onclick={() => answer({ approved: true, reason: null, session: true })}
          >{t("chat.approveSession")}</button
        >
      {/if}
      <button class="btn btn--primary btn--sm" onclick={() => answer({ approved: true, reason: null })}>{t("chat.approve")}</button>
    </div>
  {/if}
{/snippet}

<svelte:window onkeydown={keydown} />

<div class="frame">
  <div class="thread" bind:this={scroller} bind:clientHeight={height} bind:clientWidth={width} onscroll={scrolled}>
    {#if items.length === 0 && !thinking}
      <div class="empty">
        <span class="empty-icon"><Sparkles size={28} /></span>
        <h2>{t("thread.howCanHelp", { name })}</h2>
        <p class="text-label">{t(anonymous ? "anonymous.hint" : "thread.askAnything")}</p>
        <div class="suggestions">
          {#if anonymous}
            <button onclick={() => onsuggest(t("thread.suggestSearch"))}>{t("thread.suggestSearch")}</button>
          {:else if todos.length || cards.length}
            {#each todos as todo (todo.id)}
              <div class="todo-row">
                <button class="todo" title={todo.text} onclick={() => onsuggest(t("thread.suggestTodo", { todo: todo.text }))}
                  >{todo.text}</button
                >
                {#if ontododone}
                  <button
                    class="btn btn--icon done"
                    title={t("homeLoops.markDone")}
                    aria-label={t("homeLoops.markDone")}
                    onclick={() => ontododone(todo.id)}><CircleCheck size={16} /></button
                  >
                {/if}
              </div>
            {/each}
            {#each cards as item (item.card)}
              <button class="todo" title={item.text} onclick={() => onsuggest(t("thread.suggestTodo", { todo: item.text }))}
                ><span class="card-name">{item.card}</span> {item.text}</button
              >
            {/each}
          {:else}
            {#each SUGGESTIONS as suggestion (suggestion)}
              <button onclick={() => onsuggest(t(suggestion))}>{t(suggestion)}</button>
            {/each}
          {/if}
        </div>
      </div>
    {/if}
    {#each items as item, i (item.id)}
      {#if item.kind === "user"}
        <!-- Its time ends its last line, or has a line of its own after files (`stamp-alone`). -->
        {@const title = briefTitle(item.text)}
        {@const end = item.note ? "note" : item.files.length || !item.text ? "alone" : "text"}
        <div class="row user" data-id={item.id}>
          <div
            class="bubble user-bubble"
            class:with-action={onreceived && wasReceived(item)}
            style:--stamp={stampOf(item.at)}
            data-findable
          >
            {#if item.voice || item.channel === VOICE_CHANNEL}
              <span class="micro-label call-part"><AudioLines size={11} />{t(CALL_PARTS[item.voice ?? "asked"])}</span>
            {:else if item.channel}<span class="micro-label">{item.channel}</span>{/if}
            {#if title}
              <!-- What a page handed the agent: long, so its line stands for it until it's opened. -->
              <details class="handed">
                <summary class:stamp-end={end === "text"}><span class="chevron"><ChevronRight size={14} /></span>{title}</summary>
                <p>{item.text}</p>
              </details>
            {:else if item.text}<p class:stamp-end={end === "text"}>{item.text}</p>{/if}
            {#each item.files as file, j (j)}
              {#if onfile && wasReceived(item)}
                <button type="button" class="file" onclick={() => onfile(item, j)}><Paperclip size={12} color="#7aa7d9" />{file}</button>
              {:else}
                <span class="file"><Paperclip size={12} color="#7aa7d9" />{file}</span>
              {/if}
            {/each}
            {#if item.note}<span class="user-note stamp-end">{t(USER_NOTES[item.note])}</span>{/if}
            {#if end === "alone"}<span class="stamp-alone"></span>{/if}
            {#if onreceived && wasReceived(item)}
              <!-- In the corner, shown while the pointer is on it, as a reply's copy button. -->
              <button class="copy" aria-label={t("context.info")} title={t("context.info")} onclick={() => onreceived(item)}>
                <Info size={14} />
              </button>
            {/if}
          </div>
        </div>
      {:else if item.kind === "assistant"}
        {@const reply = answerable(item.text)}
        <div class="row assistant">
          <div class="bubble assistant-bubble" style:--stamp={stampOf(item.at)}>
            <span class="badge"><Sparkles size={14} /></span>
            <!-- In the badge's corner, shown while the pointer is on the reply. -->
            <button
              class="copy"
              class:done={copied === item.id}
              aria-label={t("thread.copy")}
              title={t("thread.copy")}
              onclick={() => copy(item.id, reply.text)}
            >
              {#if copied === item.id}<Check size={14} />{:else}<Copy size={14} />{/if}
            </button>
            {#if item.voice}<span class="micro-label call-part"><AudioLines size={11} />{t(CALL_PARTS[item.voice])}</span>{/if}
            <div class="prose" data-findable><Markdown text={reply.text} /></div>
          </div>
          {#if onchoose && reply.choices.length && i === items.length - 1}
            <div class="choices">
              {#each reply.choices as choice, j (j)}
                <button class="btn btn--outline btn--sm" onclick={() => onchoose(choice)}>{choice}</button>
              {/each}
            </div>
          {/if}
          {#if item.dispatchId && onmove}
            {@const dispatchId = item.dispatchId}
            <div class="message-footer">
              <button class="round" aria-label={t("thread.move")} title={t("thread.moveHint")} onclick={() => onmove(dispatchId)}>
                <Forward size={14} />
              </button>
            </div>
          {/if}
        </div>
      {:else if item.kind === "thinking"}
        {@const thoughtAt = callTime(item.at)}
        <details class="tool thought">
          <summary>
            <Brain size={12} />
            <span>{t("thread.thinking")}</span>
            <!-- Open, the whole text shows below, so the preview would repeat its first line. -->
            <span class="detail preview">{item.text.split("\n")[0]}</span>
            {#if thoughtAt}<time class="started" datetime={item.at} title={thoughtAt.whole}>{thoughtAt.shown}</time>{/if}
          </summary>
          <p class="thought-text" data-findable>{item.text}</p>
        </details>
      {:else if item.kind === "brief"}
        <!-- The assistant wrote it, not the user: collapsed, apart from the user's bubbles, and never pinned. -->
        <details class="tool brief">
          <summary>
            <ClipboardList size={12} />
            <span>{t("thread.taskFor", { agent: item.agent })}</span>
            <span class="detail preview">{item.text.split("\n")[0]}</span>
          </summary>
          <div class="prose brief-text" data-findable>{@html markdown(item.text)}</div>
        </details>
      {:else if item.kind === "carried"}
        <details class="tool thought">
          <summary>
            <Inbox size={12} />
            <span>{t("thread.fromInbox")}</span>
          </summary>
          <div class="prose carried" data-findable>{@html markdown(item.text)}</div>
        </details>
      {:else if item.kind === "tool"}
        {@const whole = wholes.get(item.callId)}
        {@const call = whole?.state === "loaded" ? withWhole(item, whole.call) : item}
        {@const arg = inlineArg(call.args)}
        {@const started = callTime(call.at)}
        <details
          class="tool {call.state}"
          data-call-id={item.callId}
          ontoggle={(e) => e.currentTarget.open && loadCall && wholes.open(item, loadCall)}
        >
          <summary>
            <Wrench size={12} />
            <span>{call.name}</span>
            {#if arg}<span class="detail" title={arg}>{arg}</span>{/if}
            {@render callState(call)}
            {#if call.steps?.length}<span class="steps-count">{t("thread.steps", { count: call.steps.length })}</span>{/if}
            {#if started}<time class="started" datetime={call.at} title={started.whole}>{started.shown}</time>{/if}
          </summary>
          {#if call.args && Object.keys(call.args).length && !arg}<pre>{JSON.stringify(call.args, null, 2)}</pre>{/if}
          {#if arg}<pre class="command">{arg}</pre>{/if}
          {#if call.steps?.length}
            <div class="steps">
              {#each call.steps as shownStep, i (i)}
                {@const wholeStep = wholes.getStep(item.callId, i)}
                {@const step = wholeStep?.state === "loaded" ? withWholeStep(shownStep, wholeStep.call) : shownStep}
                {@const stepArg = inlineArg(step.args)}
                {@const stepStarted = callTime(step.at)}
                <details
                  class="tool step {step.state}"
                  ontoggle={(e) => e.currentTarget.open && loadStep && wholes.openStep(item, i, shownStep, loadStep)}
                >
                  <summary>
                    <Wrench size={12} />
                    <span>{step.name}</span>
                    {#if stepArg}<span class="detail" title={stepArg}>{stepArg}</span>{/if}
                    {@render callState(step)}
                    {#if stepStarted}<time class="started" datetime={step.at} title={stepStarted.whole}>{stepStarted.shown}</time>{/if}
                  </summary>
                  <!-- A note a handed-off agent reports is a line of text, with no arguments. -->
                  {#if step.args && Object.keys(step.args).length && !stepArg}<pre>{JSON.stringify(step.args, null, 2)}</pre>{/if}
                  {#if stepArg}<pre class="command">{stepArg}</pre>{/if}
                  {#if step.output}<pre>{step.output}</pre>{/if}
                  {#if wholeStep?.state === "loading"}<p class="text-caption whole-note">{t("thread.loadingStep")}</p>{/if}
                  {#if wholeStep?.state === "failed"}<p class="text-caption whole-note">{t("thread.stepFailed")}</p>{/if}
                </details>
                {@render approveHere(step)}
              {/each}
            </div>
          {/if}
          {#if call.output}<pre>{call.output}</pre>{/if}
          {#if call.subagent}<div class="subagent-status"><SubagentStatus status={call.subagent} /></div>{/if}
          {#if whole?.state === "loading"}<p class="text-caption whole-note">{t("thread.loadingCall")}</p>{/if}
          {#if whole?.state === "failed"}<p class="text-caption whole-note">{t("thread.callFailed")}</p>{/if}
        </details>
        {@render approveHere(call)}
      {:else if item.kind === "notice"}
        <p class="text-caption notice" data-findable><Bell size={12} />{item.text}</p>
      {:else if item.kind === "model"}
        <p class="text-caption notice" data-findable><Cpu size={12} />{t("thread.modelChanged", { model: item.name })}</p>
      {:else if item.kind === "held"}
        <p class="text-caption notice"><Hourglass size={12} />{t("thread.held")}</p>
      {:else if item.kind === "transcript"}
        <p class="text-caption" data-findable>{t("thread.heard", { language: item.language, text: item.text })}</p>
      {:else if item.kind === "error"}
        <div class="notice-warn">
          <TriangleAlert size={16} />
          <div data-findable>
            <strong>{t("thread.somethingWrong")}</strong>
            <p class="text-meta">{item.message}</p>
          </div>
        </div>
      {:else if item.kind === "stopped"}
        <p class="text-caption">{t("thread.stopped")}</p>
      {/if}
    {/each}
    {#if thinking}
      <div class="thinking">{t("thread.thinking")} <span class="dots"><i></i><i></i><i></i></span></div>
    {/if}
    {#if end}{@render end()}{/if}
  </div>
  <!-- Over the thread's top, like an editor's sticky scroll: what the reply below answers. Its own row stays as it
       is, so following the newest content never moves. -->
  {#if finding}
    <FindBar bind:this={findBar} root={scroller} content={items} onclose={() => (finding = false)} />
  {/if}
  {#if asked}
    <button class="asked" class:under-find={finding} title={t("thread.goToMessage")} onclick={toAsked}>
      <span class="asked-text">{briefTitle(asked.text) ?? (asked.text || asked.files.join(", "))}</span>
    </button>
  {/if}
  <!-- Over the thread's foot, just above the composer, so showing it never moves the messages. -->
  {#if follow && away}
    <button class="to-bottom" onclick={toBottom}>↓ {t("thread.goToBottom")}</button>
  {/if}
</div>

<style>
  .frame {
    position: relative;
    flex: 1;
    display: flex;
    flex-direction: column;
    /* In a row (a coding task's work), as narrow as its room: its long lines wrap or are cut there, never widen it. */
    min-width: 0;
    min-height: 0;
  }
  .to-bottom {
    position: absolute;
    bottom: 6px;
    left: 50%;
    transform: translateX(-50%);
    padding: 2px 10px;
    border: none;
    border-radius: var(--radius-full);
    background: var(--surface-glass-bg);
    backdrop-filter: var(--surface-glass-blur);
    color: var(--color-text-muted);
    font-size: var(--font-size-xs);
    cursor: pointer;
  }
  .asked {
    position: absolute;
    top: 8px;
    right: 16px;
    z-index: 1;
    max-width: 68%;
    padding: 8px 12px;
    border: 1px solid var(--color-border);
    /* The user's bubble, where it was. */
    border-radius: 16px;
    border-bottom-right-radius: 8px;
    /* Solid, so the reply scrolling under it doesn't show through; tinted like the user's bubbles. */
    background: color-mix(in srgb, var(--color-action-primary) 12%, var(--color-bg-page));
    box-shadow: var(--shadow-popover);
    color: var(--color-text-primary);
    font: inherit;
    font-size: 0.92rem;
    line-height: 1.55;
    text-align: left;
    cursor: pointer;
  }
  /* The find bar takes the thread's top right corner. */
  .asked.under-find {
    top: 56px;
  }
  /* Its line breaks run together, so a blank line between paragraphs doesn't take one of the three lines with only
   the ellipsis on it. */
  .asked-text {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 3;
    line-clamp: 3;
    overflow: hidden;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .to-bottom:hover {
    color: var(--color-text-primary);
    text-decoration: underline;
  }
  .thread {
    flex: 1;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 16px 16px 8px;
  }
  .row {
    display: flex;
    flex-direction: column;
    max-width: 90%;
  }
  .row.user {
    align-self: flex-end;
    align-items: flex-end;
    max-width: 90%;
  }
  /* Its time, WhatsApp style: at the end of its last line when it fits, else right-aligned on a line of its own,
     never over the text. Drawn from --stamp, so find and copying the text leave it out. --stamp-pull takes it into
     the bubble's right padding, near its edge; low enough to pass under a reply's badge on a one-line reply. */
  .stamp-end::after,
  .assistant-bubble :global(.prose > :is(p, h1, h2, h3, h4, h5, h6):last-child::after),
  .assistant-bubble :global(.prose > :is(ul, ol):last-child > li:last-child::after),
  .assistant-bubble :global(.prose > blockquote:last-child > :last-child::after) {
    content: var(--stamp);
    float: right;
    margin: 1rem var(--stamp-pull) -0.45rem 10px;
    font-size: 0.68rem;
    font-weight: normal;
    font-style: normal;
    line-height: 1;
    white-space: nowrap;
    color: var(--color-text-muted);
  }
  /* A reply that ends in anything else (code, a table, an app) has it on a line of its own. */
  .stamp-alone::after,
  .assistant-bubble :global(.prose:not(:has(> :is(p, h1, h2, h3, h4, h5, h6, ul, ol, blockquote):last-child))::after) {
    content: var(--stamp);
    display: block;
    margin: 4px var(--stamp-pull) 0 0;
    text-align: right;
    font-size: 0.68rem;
    line-height: 1;
    color: var(--color-text-muted);
  }
  .bubble {
    /* Holds the floated time, 7px from its right edge. */
    --stamp-pull: -5px;
    display: flow-root;
    position: relative;
    padding: 8px 12px;
    border-radius: 16px;
    font-size: 0.92rem;
    line-height: 1.55;
    backdrop-filter: var(--surface-glass-blur);
    overflow-wrap: anywhere;
  }
  .user-bubble {
    background: color-mix(in srgb, var(--color-action-primary) 12%, transparent);
    border-bottom-right-radius: 8px;
  }
  .user-bubble p {
    margin: 0;
    white-space: pre-wrap;
  }
  .handed summary {
    display: block;
    list-style: none;
    cursor: pointer;
  }
  .handed summary::-webkit-details-marker {
    display: none;
  }
  .handed .chevron {
    display: inline-flex;
    margin-right: 4px;
    vertical-align: -2px;
    color: var(--color-text-muted);
    transition: transform 0.12s ease;
  }
  .handed[open] .chevron {
    transform: rotate(90deg);
  }
  .handed p {
    clear: both;
    margin-top: 6px;
    padding-top: 6px;
    border-top: 1px solid var(--color-border);
    font-size: var(--font-size-xs);
  }
  .file {
    display: flex;
    width: fit-content;
    padding: 1px 4px;
    border: 1px solid #7aa7d9;
    border-radius: var(--radius-sm, 6px);
    align-items: center;
    gap: 4px;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
    margin-top: 6px;
  }
  button.file {
    background: none;
    font-family: inherit;
    text-align: left;
    cursor: pointer;
  }
  button.file:hover {
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-primary);
  }
  .call-part {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
  .user-note {
    display: block;
    margin-top: 4px;
    font-size: var(--font-size-xs);
    font-style: italic;
    color: var(--color-text-muted);
  }
  .assistant-bubble {
    background: var(--color-bg-hover-ghost);
    border: 1px solid var(--color-border);
    border-bottom-left-radius: 8px;
    padding-right: 36px;
    --stamp-pull: -29px;
  }
  /* The badge and the buttons in its corner keep to the top, clear of the time in the bottom corner even in a
     one-line message. */
  .badge {
    position: absolute;
    top: 6px;
    right: 12px;
    color: var(--color-brand);
  }
  .copy {
    position: absolute;
    top: 2px;
    right: 6px;
    display: grid;
    place-items: center;
    width: 26px;
    height: 22px;
    border: none;
    border-radius: var(--radius-sm);
    background: transparent;
    color: var(--color-text-muted);
    cursor: pointer;
    opacity: 0;
    transition: opacity 0.12s ease;
  }
  .copy:hover {
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-primary);
  }
  .user-bubble.with-action {
    padding-right: 36px;
    --stamp-pull: -29px;
  }
  .assistant-bubble:hover .copy,
  .user-bubble:hover .copy,
  .copy:focus-visible,
  .copy.done {
    opacity: 1;
  }
  .assistant-bubble:hover .badge,
  .assistant-bubble:has(.copy:focus-visible) .badge,
  .assistant-bubble:has(.copy.done) .badge {
    opacity: 0;
  }
  /* No hover on a touch screen: it stays. */
  @media (hover: none) {
    .copy {
      opacity: 1;
    }
    .badge {
      display: none;
    }
  }
  .message-footer {
    display: flex;
    gap: 6px;
    margin-top: 8px;
  }
  .choices {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 8px;
  }
  .choices .btn {
    border-color: #7aa7d9;
    color: #7aa7d9;
    background: rgba(122, 167, 217, 0.08);
  }
  .choices .btn:hover {
    background: rgba(122, 167, 217, 0.16);
  }
  .round {
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    border-radius: 50%;
    border: 1px solid var(--color-border);
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-muted);
    cursor: pointer;
  }
  .round:hover {
    color: var(--color-text-primary);
  }
  /* Never wider than the conversation, which may share the page with others: what's long is cut short or scrolls. */
  .tool,
  .thinking {
    align-self: flex-start;
    max-width: 100%;
    min-width: 0;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  /* Closed, a call is a line at most 90% as wide as the conversation, as a message is, however wide that is (alone, or
   beside others): its command is cut short there. Open, it's a card as wide as it needs. */
  .tool:not([open]),
  .thinking {
    max-width: 90%;
  }
  .tool summary,
  .thinking {
    display: inline-flex;
    max-width: 100%;
    align-items: center;
    gap: 6px;
    padding: 3px 10px;
    line-height: 1.3;
    border-radius: var(--radius-full);
    border: 1px solid var(--color-border);
    background: var(--color-bg-hover-ghost);
    list-style: none;
    cursor: pointer;
  }
  /* A long command must not squeeze the icon, name or time out of the row: only the glimpse shrinks. */
  .tool summary > :global(:not(.detail)) {
    flex-shrink: 0;
  }
  /* Waiting for the user is no fault: the accent, as what waits elsewhere; only a rejection is red. */
  .awaiting {
    color: var(--color-accent);
    font-weight: 600;
  }
  .denied {
    color: var(--color-danger);
    font-weight: 600;
  }
  .approve-here {
    align-self: flex-start;
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: -2px;
  }
  .tool summary::-webkit-details-marker {
    display: none;
  }
  .tool pre {
    margin-top: 8px;
    max-width: min(800px, 100%);
  }
  .tool pre.command {
    opacity: 0.85;
  }
  .tool[open] > summary > .detail {
    display: none;
  }
  /* Open, a call is one card: its name on top, then what it was about and what it gave back, each a section. */
  .tool[open] {
    width: min(800px, 100%);
    /* overflow: hidden takes away a flex item's minimum height: without this, the thread, a column that
       scrolls, shrinks the open card to its borders once it's longer than the screen. */
    flex-shrink: 0;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
    background: var(--color-bg-hover-ghost);
    overflow: hidden;
  }
  .tool[open] > summary {
    display: flex;
    border: 0;
    border-radius: 0;
    background: none;
  }
  .tool[open] > :not(summary) {
    margin: 0;
    max-width: none;
    border-top: 1px solid var(--color-border);
  }
  .tool[open] > pre {
    border-width: 1px 0 0;
    border-radius: 0;
    background: none;
  }
  .tool[open] > .steps {
    padding: 8px 12px 8px 24px;
    border-left: 0;
  }
  .tool[open] > .thought-text,
  .tool[open] > .carried,
  .tool[open] > .brief-text {
    padding: 10px 12px;
  }
  .tool[open] > .whole-note {
    padding: 6px 12px;
  }
  /* Its command or argument is a glimpse, cut short at the line's end; opening the call shows it whole. */
  .detail {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-family: var(--font-mono);
    opacity: 0.8;
  }
  .thought .detail {
    font-family: inherit;
    font-style: italic;
  }
  .brief .detail {
    font-family: inherit;
  }
  .thought[open] .preview {
    display: none;
  }
  .notice {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .carried,
  .brief-text {
    margin-top: 8px;
    max-width: min(800px, 100%);
  }
  .thought-text {
    margin-top: 8px;
    max-width: min(800px, 100%);
    white-space: pre-wrap;
    font-style: italic;
  }
  .stopped {
    color: var(--color-danger);
  }
  .steps-count {
    color: var(--color-text-muted);
  }
  /* At the row's end, where the time of a message ends its bubble. */
  .started {
    flex: none;
    margin-left: auto;
    padding-left: 6px;
    border-left: 1px solid var(--color-border);
    color: var(--color-text-muted);
    font-size: var(--font-size-xs);
    font-variant-numeric: tabular-nums;
  }
  .steps {
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin-top: 8px;
    padding-left: 12px;
    border-left: 1px solid var(--color-border);
  }
  .dots {
    display: inline-flex;
    gap: 3px;
  }
  .dots i {
    width: 5px;
    height: 5px;
    border-radius: 50%;
    background: currentColor;
    animation: pulse 1.1s ease-in-out infinite;
  }
  .dots i:nth-child(2) {
    animation-delay: 0.18s;
  }
  .dots i:nth-child(3) {
    animation-delay: 0.36s;
  }
  @keyframes pulse {
    0%,
    100% {
      opacity: 0.35;
      transform: scale(0.85);
    }
    50% {
      opacity: 1;
      transform: scale(1.15);
    }
  }
  .notice-warn {
    display: flex;
    gap: 10px;
    padding: 10px 12px;
    border-radius: var(--radius-md);
    border: 1px solid color-mix(in srgb, var(--color-warn) 40%, var(--color-border));
    background: color-mix(in srgb, var(--color-warn) 10%, transparent);
    color: var(--color-warn);
    max-width: min(800px, 100%);
  }
  .notice-warn strong {
    color: var(--color-text-primary);
  }
  .notice-warn p {
    margin: 2px 0 0;
  }
  .empty {
    margin: auto;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
    text-align: center;
  }
  .empty-icon {
    display: grid;
    place-items: center;
    width: 60px;
    height: 60px;
    border-radius: 50%;
    background: color-mix(in srgb, var(--color-brand) 18%, transparent);
    color: var(--color-brand);
  }
  .empty h2 {
    margin: 0;
    font-size: 18px;
    font-weight: 600;
  }
  .empty .text-label {
    max-width: 320px;
  }
  .suggestions {
    display: flex;
    flex-direction: column;
    gap: 8px;
    width: min(460px, 100%);
    margin-top: 8px;
  }
  .card-name {
    color: var(--color-text-muted);
    font-size: 0.85em;
    margin-right: 4px;
  }
  .todo-row {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .todo-row .todo {
    flex: 1;
    min-width: 0;
  }
  .suggestions .todo-row button.done {
    padding: 6px;
    border: none;
    background: none;
  }
  .suggestions button {
    padding: 11px 14px;
    border-radius: var(--radius-md);
    border: 1px solid var(--color-border);
    background: var(--color-bg-hover-ghost);
    text-align: left;
    cursor: pointer;
    transition:
      background 0.12s ease,
      border-color 0.12s ease;
  }
  /* An open loop's text can run long: up to three lines, cut. */
  .suggestions button.todo {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 3;
    line-clamp: 3;
    overflow: hidden;
    line-height: 1.4;
  }
  .suggestions button:hover {
    background: var(--color-bg-card-hover);
    border-color: var(--color-divider);
  }
</style>
