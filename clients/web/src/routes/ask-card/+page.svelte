<script lang="ts">
  // The Ask card a plugin's page shows (src/lib/askCard.ts, docs/ask-card.md): a question box whose questions go on in
  // the page's own conversation, never the inbox, and the answer as it's written. Framed by the plugin's page, which
  // only says what it shows; the app's layout leaves it alone (routes/+layout.svelte's `standalone`).
  import { onMount } from "svelte";
  import { page } from "$app/state";
  import { resolve } from "$app/paths";
  import ArrowUp from "@lucide/svelte/icons/arrow-up";
  import { DaemonClient } from "$lib/api/client";
  import { ApiError, isAbort } from "$lib/api/errors";
  import { HttpTransport } from "$lib/api/transport";
  import { answered, askPage, NO_ANSWER, OPEN_CONVERSATION, SIZE, type AnswerState } from "$lib/askCard";
  import { withoutMarkers } from "$lib/chat/choices";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import { pagesOrigin } from "$lib/pages";
  import { theme, type ThemePreference } from "$lib/theme.svelte";
  import Markdown from "$lib/ui/Markdown.svelte";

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
  const asking = $derived(["working", "tool"].includes(answer.status));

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
    return () => {
      sized.disconnect();
      removeEventListener("storage", themed);
      running?.abort();
    };
  });

  async function load(): Promise<void> {
    try {
      threadId = await client.pageQuestions.conversation(plugin);
    } catch (e) {
      problem = e instanceof ApiError && e.status === 401 ? t("askCard.notPaired") : describe(e);
    }
  }

  async function ask(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    const text = question.trim();
    if (!text || asking) return;
    running = new AbortController();
    answer = { ...NO_ANSWER, status: "working" };
    problem = "";
    try {
      const context = await askPage(window.parent, pageOrigin, window);
      const started = await client.pageQuestions.ask(plugin, text, context);
      threadId = started.thread_id;
      question = "";
      for await (const ran of client.pageQuestions.events(started.run_id, running.signal)) answer = answered(answer, ran);
      if (asking) answer = { ...answer, status: "done" };
    } catch (e) {
      if (isAbort(e)) return;
      answer = { ...answer, status: "error", error: e instanceof ApiError && e.status === 401 ? t("askCard.notPaired") : describe(e) };
    } finally {
      running = null;
      input?.focus();
    }
  }

  async function startNew(): Promise<void> {
    try {
      await client.pageQuestions.startNew(plugin);
      threadId = null;
      answer = NO_ANSWER;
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
  <form class="row" onsubmit={ask}>
    <input
      class="input"
      bind:this={input}
      bind:value={question}
      placeholder={t("askCard.placeholder")}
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

  {#if answer.status !== "idle"}
    <div class="answer">
      {#if answer.text}
        <div class="prose"><Markdown text={withoutMarkers(answer.text)} /></div>
      {/if}
      {#if answer.status === "working" && !answer.text}
        <p class="text-meta status"><span class="spinner small"></span>{t("askCard.thinking")}</p>
      {:else if answer.status === "tool"}
        <p class="text-meta status"><span class="spinner small"></span>{t("askCard.usingTool")}</p>
      {:else if answer.status === "waiting"}
        <p class="text-meta status">{t("askCard.waiting")}</p>
      {:else if answer.status === "error"}
        <p class="error-text">{answer.error}</p>
      {/if}
    </div>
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
