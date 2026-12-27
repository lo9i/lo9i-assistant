<script lang="ts">
  // The Ask card a plugin's page shows (src/lib/askCard.ts, docs/ask-card.md): a question box whose questions go on in
  // the page's own conversation, never the inbox, and the answer as it's written. Framed by the plugin's page, which
  // only says what it shows. What the assistant needs from the user (an approval, a question) is asked and answered in
  // the card, with Chat's own dialogs drawn in place. The app's layout leaves it alone (routes/+layout.svelte's `standalone`).
  import { onMount } from "svelte";
  import { page } from "$app/state";
  import { resolve } from "$app/paths";
  import ArrowUp from "@lucide/svelte/icons/arrow-up";
  import { DaemonClient } from "$lib/api/client";
  import { ApiError, isAbort } from "$lib/api/errors";
  import { HttpTransport } from "$lib/api/transport";
  import type { ApprovalRequired, Decision } from "$lib/api/types";
  import { answered, askPage, asksHere, CONVERSATION, goingOn, NO_ANSWER, OPEN_CONVERSATION, SIZE, type AnswerState } from "$lib/askCard";
  import { answerable } from "$lib/chat/choices";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import { pagesOrigin } from "$lib/pages";
  import { theme, type ThemePreference } from "$lib/theme.svelte";
  import ApprovalModal from "$lib/ui/chat/ApprovalModal.svelte";
  import { provideInlineDialogs } from "$lib/ui/inlineDialogs";
  import Markdown from "$lib/ui/Markdown.svelte";

  provideInlineDialogs();
  const client = new DaemonClient(new HttpTransport());
  const plugin = page.url.searchParams.get("plugin") ?? "";
  const pageOrigin = pagesOrigin(window.location);
  const conversationsHref = resolve("/conversations");

  let question = $state("");
  let answer = $state<AnswerState>(NO_ANSWER);
  let threadId = $state<string | null>(null);
  let problem = $state("");
  let root = $state<HTMLElement | null>(null);
  let input = $state<HTMLInputElement | null>(null);
  let running: AbortController | null = null;
  // Counts the runs shown, so what was read before one started isn't shown after it.
  let turn = 0;
  // What the run stopped for, and the answers given so far: it goes on once each has one.
  let pending = $state.raw<ApprovalRequired[]>([]);
  let decisions = $state.raw<Record<string, Decision>>({});
  const asking = $derived(["working", "tool"].includes(answer.status));
  const asked = $derived(pending.find((p) => !(p.interrupt_id in decisions)));
  const shown = $derived(answerable(answer.text));

  onMount(() => {
    void load();
    // The page is told the card's height, so its frame fits it.
    const sized = new ResizeObserver(() => {
      if (root) window.parent.postMessage({ type: SIZE, height: root.offsetHeight }, pageOrigin);
    });
    if (root) sized.observe(root);
    // The app's theme, changed in another of its tabs or in the app around this page, is kept in this origin's
    // storage, which tells every other document of it.
    const themed = (event: StorageEvent) => {
      if (event.key === "lo9i.theme") theme.set((event.newValue ?? "dark") as ThemePreference);
    };
    addEventListener("storage", themed);
    // What waits may have been answered in the conversation, or asked there, while the user was elsewhere.
    const back = () => void readPending();
    addEventListener("focus", back);
    return () => {
      sized.disconnect();
      removeEventListener("storage", themed);
      removeEventListener("focus", back);
      running?.abort();
    };
  });

  /** Shows what the page's conversation is at: a reply still running there, or what it waits for. */
  async function load(): Promise<void> {
    try {
      threadId = await client.pageQuestions.conversation(plugin);
      if (!threadId) return;
      tell(false);
      const runs = await client.runs.inProgress();
      const run = runs.find((r) => r.thread_id === threadId);
      if (run && !asking) await follow(async () => run);
      else await readPending();
    } catch (e) {
      problem = said(e);
    }
  }

  const said = (e: unknown) => (e instanceof ApiError && e.status === 401 ? t("askCard.notPaired") : describe(e));

  /** What the conversation waits for now, unless something ran here meanwhile. */
  async function readPending(): Promise<void> {
    if (!threadId || asking) return;
    const before = turn;
    try {
      const waiting = await client.conversations.approvals(threadId);
      if (turn === before) wait(waiting);
    } catch {
      // Read again the next time the card is come back to.
    }
  }

  function wait(waiting: ApprovalRequired[]): void {
    pending = waiting;
    if (waiting.length) answer = { ...answer, status: "waiting" };
    else if (answer.status === "waiting") answer = { ...answer, status: answer.text ? "done" : "idle" };
  }

  function submit(event: SubmitEvent): void {
    event.preventDefault();
    void send(question.trim());
  }

  /** Asks `text`; while the run waits for an answer, it takes that one's place, as any message there. */
  async function send(text: string): Promise<void> {
    if (!text || asking) return;
    answer = NO_ANSWER;
    pending = [];
    await follow(async () => {
      const context = await askPage(window.parent, pageOrigin, window);
      const started = await client.pageQuestions.ask(plugin, text, context);
      threadId = started.thread_id;
      question = "";
      return started;
    }, true);
    if (!pending.length) input?.focus();
  }

  /** The user's answer to what's asked; the run goes on once nothing else waits for one. */
  async function decide(id: string, decision: Decision): Promise<void> {
    decisions = { ...decisions, [id]: decision };
    const [thread, waiting] = [threadId, pending];
    if (asked || !thread) return;
    const given = decisions;
    let started = false;
    answer = goingOn(answer, "working");
    pending = [];
    await follow(async () => {
      const still = new Set((await client.conversations.approvals(thread)).map((a) => a.interrupt_id));
      if (!waiting.every((w) => still.has(w.interrupt_id))) throw new AnsweredElsewhere();
      const run = await client.pageQuestions.answer(thread, given);
      started = true;
      return run;
    });
    // It never reached the daemon: asked again, with why.
    if (!started && answer.status === "error") {
      problem = answer.error;
      answer = { ...answer, status: "idle", error: "" };
      await readPending();
    }
  }

  class AnsweredElsewhere extends Error {
    override toString = () => t("askCard.answeredElsewhere");
  }

  /** Shows the run `start` starts until it ends, and then what it stopped for. `wrote`: the user wrote it here. */
  async function follow(start: () => Promise<{ run_id: string }>, wrote = false): Promise<void> {
    turn += 1;
    const stop = (running = new AbortController());
    const waiting = new Map<string, ApprovalRequired>();
    answer = { ...answer, status: "working", error: "" };
    decisions = {};
    problem = "";
    try {
      const { run_id } = await start();
      let first = true;
      for await (const ran of client.pageQuestions.events(run_id, stop.signal)) {
        // Told at its first event: a new conversation can be opened from then on.
        if (first) tell(wrote);
        first = false;
        if (ran.type === "ApprovalRequired") waiting.set(ran.interrupt_id, ran);
        answer = answered(answer, ran);
      }
      if (asking) answer = { ...answer, status: "done" };
      pending = [...waiting.values()];
    } catch (e) {
      if (!isAbort(e)) answer = { ...answer, status: "error", error: said(e) };
    } finally {
      running = null;
    }
  }

  /** Tells the web app around the page which conversation this is (routes/pages/[name]). */
  function tell(wrote: boolean): void {
    if (window.top !== window) window.top?.postMessage({ type: CONVERSATION, threadId, asked: wrote }, window.location.origin);
  }

  async function startNew(): Promise<void> {
    try {
      await client.pageQuestions.startNew(plugin);
      threadId = null;
      answer = NO_ANSWER;
      pending = [];
      turn += 1;
      tell(false);
      input?.focus();
    } catch (e) {
      problem = describe(e);
    }
  }

  /** The web app around the page opens it beside the open conversations (routes/pages/[name]). */
  function open(event: MouseEvent): void {
    if (window.top === window || !threadId) return;
    event.preventDefault();
    window.top?.postMessage({ type: OPEN_CONVERSATION, threadId }, window.location.origin);
  }
</script>

<!-- A card as the plugins' pages draw theirs (the same glass, border and radius): its title, and its conversation's
     links beside it once there is one. -->
<section class="ask surface--glass" bind:this={root} aria-labelledby="ask-title">
  <header class="head">
    <h2 class="title" id="ask-title">{t("askCard.title")}</h2>
    {#if threadId}
      <p class="links text-caption">
        <a href={conversationsHref} target="_top" onclick={open}>{t("askCard.open")}</a>
        <button class="link" type="button" title={t("askCard.newTitle")} disabled={asking} onclick={startNew}>{t("askCard.new")}</button>
      </p>
    {/if}
  </header>
  <form class="row" onsubmit={submit}>
    <input
      class="input"
      bind:this={input}
      bind:value={question}
      placeholder={asked ? t("askCard.orWrite") : t("askCard.placeholder")}
      aria-label={t("askCard.placeholder")}
      maxlength="4000"
      disabled={asking}
    />
    <button
      class="btn btn--primary btn--icon send"
      type="submit"
      title={t("askCard.send")}
      aria-label={t("askCard.send")}
      disabled={asking || !question.trim()}
    >
      <ArrowUp size={14} />
    </button>
  </form>

  {#if answer.text || !["idle", "waiting"].includes(answer.status)}
    <div class="answer">
      {#if shown.text}
        <div class="prose"><Markdown text={shown.text} /></div>
      {/if}
      {#if answer.status === "working" && !answer.text}
        <p class="text-meta status"><span class="spinner small"></span>{t("askCard.thinking")}</p>
      {:else if answer.status === "tool"}
        <p class="text-meta status"><span class="spinner small"></span>{t("askCard.usingTool")}</p>
      {:else if answer.status === "error"}
        <p class="error-text">{answer.error}</p>
      {/if}
    </div>
  {/if}

  {#if answer.status === "done" && shown.choices.length}
    <div class="choices">
      {#each shown.choices as choice (choice)}
        <button class="btn btn--neutral btn--sm" onclick={() => send(choice)}>{choice}</button>
      {/each}
    </div>
  {/if}

  {#if asked && asksHere(asked.request)}
    {@const id = asked.interrupt_id}
    {#key id}
      <ApprovalModal approval={asked} onanswer={(d) => void decide(id, d)} onhide={() => {}} />
    {/key}
  {:else if asked}
    <p class="text-meta status">{t("askCard.waiting")}</p>
  {/if}

  {#if problem}
    <p class="error-text text-meta">{problem}</p>
  {/if}
</section>

<style>
  /* No page around it: the plugin's page shows through. */
  :global(html),
  :global(body) {
    background: transparent;
    min-height: 0;
  }
  /* The page's cards are 16px from their edges with a small title (the extras' pages' .card and .card-title). */
  .ask {
    display: grid;
    gap: 8px;
    padding: 12px 16px 14px;
  }
  .head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    min-width: 0;
  }
  .title {
    margin: 0;
    font-size: var(--font-size-sm);
    font-weight: 600;
  }
  .links {
    display: flex;
    gap: 12px;
    margin: 0;
    white-space: nowrap;
  }
  .row {
    display: flex;
    gap: 6px;
  }
  .row .input {
    min-height: 32px;
    padding: 6px 10px;
  }
  /* Clearly on once there's something to ask (the theme's primary action, its icon in the colour on it); before that a
     quiet outline rather than a faded block. */
  .send {
    --btn-icon-size: 32px;
    flex: none;
    color: var(--color-action-on-primary);
  }
  .send:hover:not(:disabled) {
    color: var(--color-action-on-primary);
    background: var(--color-action-primary);
  }
  .send:disabled {
    opacity: 1;
    cursor: default;
    background: transparent;
    border-color: var(--color-border);
    color: var(--color-text-faint);
  }
  .answer {
    max-height: 260px;
    overflow-y: auto;
    padding: 8px 10px;
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--color-text-primary) 4%, transparent);
  }
  .choices {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .status {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 0;
  }
  .prose + .status {
    margin-top: 6px;
  }
  .spinner.small {
    width: 12px;
    height: 12px;
    border-width: 2px;
  }
  .link {
    border: 0;
    padding: 0;
    background: none;
    color: var(--color-text-muted);
    cursor: pointer;
  }
  .link:hover:not(:disabled) {
    color: var(--color-text-primary);
  }
  .error-text {
    margin: 0;
  }
</style>
