<script lang="ts">
  // The Ask card of a plugin's page (docs/ask-card.md), in the same place on all of them: a tab at the page's right edge,
  // which opens a narrow panel over it with the page's own conversation, never the inbox. The page only says it can be
  // asked about and what it shows (lib/askCard.ts). What the assistant needs from the user (an approval, a question) is
  // asked and answered in the panel, with Chat's own dialogs drawn in place. Questions are written in Chat's own message
  // box (Composer), files pasted, dropped on the panel or attached included.
  import { onMount, tick } from "svelte";
  import ArrowUpRight from "@lucide/svelte/icons/arrow-up-right";
  import MessageCircleQuestion from "@lucide/svelte/icons/message-circle-question";
  import Paperclip from "@lucide/svelte/icons/paperclip";
  import Plus from "@lucide/svelte/icons/plus";
  import X from "@lucide/svelte/icons/x";
  import { DaemonClient } from "$lib/api/client";
  import { HttpTransport, partClientId } from "$lib/api/transport";
  import type { RunAnnounced } from "$lib/api/types";
  import { askPage, asksHere, offered } from "$lib/askCard";
  import { askCardShown } from "$lib/askCardShown.svelte";
  import { AskExchange } from "$lib/askExchange.svelte";
  import { answerable } from "$lib/chat/choices";
  import { carriesFiles, droppedFiles } from "$lib/chat/dropped";
  import type { ChatItem } from "$lib/chat/transcript";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { pagesOrigin } from "$lib/pages";
  import { pluginLabel } from "$lib/plugins";
  import { askPanel } from "$lib/sidebar.svelte";
  import ApprovalModal from "$lib/ui/chat/ApprovalModal.svelte";
  import Composer from "$lib/ui/chat/Composer.svelte";
  import { provideInlineDialogs } from "$lib/ui/inlineDialogs";
  import Markdown from "$lib/ui/Markdown.svelte";
  import { openConversation } from "$lib/ui/openConversation";

  /** `frame` is the page's, `plugin` whose it is. */
  let { plugin, frame }: { plugin: string; frame: HTMLIFrameElement | null } = $props();

  // The panel shows the end of a long conversation; all of it is in Chat.
  const SHOWN = 40;

  provideInlineDialogs();
  const { client, hub, chats, notices } = useDaemon();
  // Asks under an id of its own, so the conversation open in Chat shows its runs as any other client's.
  const own = new DaemonClient(new HttpTransport(partClientId(client.clientId, "ask")), client.following, client.followingLogs);
  // The page's plugin is this component's for good: another page gets another (routes/pages/[name]).
  // svelte-ignore state_referenced_locally
  const exchange = new AskExchange(own, plugin);
  const conversations = resource((c) => c.conversations.list(), ["conversations"]);

  let offer = $state<{ about: string } | null>(null);
  let question = $state("");
  let files = $state<File[]>([]);
  let input = $state<Composer | null>(null);
  let tab = $state<HTMLButtonElement | null>(null);
  let panel = $state<HTMLElement | null>(null);
  let body = $state<HTMLElement | null>(null);

  const open = $derived(offer !== null && !askPanel.collapsed);
  const about = $derived(offer?.about || pluginLabel(plugin));
  const waiting = $derived(conversations.data?.find((c) => c.thread_id === exchange.threadId)?.waiting ?? false);
  const SHOWN_KINDS = ["user", "assistant", "error", "notice", "held", "stopped"];
  const items = $derived(exchange.transcript.items.filter((i) => SHOWN_KINDS.includes(i.kind)).slice(-SHOWN));
  const last = $derived(exchange.transcript.items.at(-1));
  const usingTool = $derived(last?.kind === "tool" && last.state === "running");
  const thinking = $derived(exchange.busy && last !== undefined && last.kind !== "assistant");
  const choices = $derived(!exchange.busy && last?.kind === "assistant" ? answerable(last.text).choices : []);
  const said = (item: Extract<ChatItem, { kind: "assistant" }>) => answerable(item.text).text;

  onMount(() => {
    void exchange.load();
    const heard = (data: Record<string, unknown>) => exchange.heard(data as unknown as RunAnnounced);
    const stops = [
      hub.on(["run", "run_finished"], heard),
      hub.onReconnect(() => {
        if (!exchange.busy) void exchange.load();
      }),
    ];
    return () => {
      stops.forEach((stop) => stop());
      exchange.close();
    };
  });

  $effect(() => {
    askCardShown.threadId = open ? exchange.threadId : null;
    return () => (askCardShown.threadId = null);
  });

  // The newest shows, as it's written and when the panel opens.
  $effect(() => {
    void [exchange.transcript, exchange.asked, open];
    void tick().then(() => body?.scrollTo({ top: body.scrollHeight }));
  });

  function onmessage(event: MessageEvent): void {
    const heard = offered(event, frame?.contentWindow, pagesOrigin(window.location));
    if (heard) offer = heard === "gone" ? null : heard;
  }

  async function show(shown: boolean): Promise<void> {
    if (askPanel.collapsed === shown) askPanel.toggle();
    await tick();
    (shown ? input : tab)?.focus();
  }

  /** Esc closes it, from inside it or with the focus nowhere: over it, a dialog of the app's takes its own. */
  function onkeydown(event: KeyboardEvent): void {
    if (event.key !== "Escape" || !open) return;
    if (event.target === document.body || panel?.contains(event.target as Node)) void show(false);
  }

  async function send(text: string, attached: File[] = []): Promise<boolean> {
    const page = frame?.contentWindow;
    const context = () => (page && offer ? askPage(page, pagesOrigin(window.location), window) : Promise.resolve(""));
    // Listed with the open conversations, as one written in Chat, without leaving the page.
    return await exchange.send(text, attached, context, (threadId) => void chats.opened(threadId).catch((e: unknown) => notices.report(e)));
  }

  /** The box was emptied as it was sent: it gets back what didn't go, unless something was written meanwhile. */
  async function submit(text: string, attached: File[]): Promise<void> {
    if (!(await send(text, attached)) && !question && files.length === 0) [question, files] = [text, attached];
  }

  function drop(event: DragEvent): void {
    if (!event.dataTransfer || !carriesFiles(event.dataTransfer)) return;
    event.preventDefault();
    const dropped = droppedFiles(event.dataTransfer);
    files = [...files, ...dropped.files];
    if (dropped.folders) notices.notify(t("chat.noFolders"), "warning");
  }

  async function startNew(): Promise<void> {
    await exchange.startNew();
    input?.focus();
  }
</script>

<svelte:window {onmessage} {onkeydown} />

{#if offer}
  <div class="layer">
    <button class="tab" class:away={open} bind:this={tab} aria-expanded={open} tabindex={open ? -1 : 0} onclick={() => show(true)}>
      <MessageCircleQuestion size={14} aria-hidden="true" />
      <span>{t("askCard.tab")}</span>
      {#if waiting}<i class="dot" role="img" aria-label={t("nav.waiting")} title={t("nav.waiting")}></i>{/if}
    </button>

    <div
      class="panel"
      class:open
      role="dialog"
      aria-label={t("askCard.title")}
      tabindex="-1"
      inert={!open}
      bind:this={panel}
      ondragover={(e) => carriesFiles(e.dataTransfer) && e.preventDefault()}
      ondrop={drop}
    >
      <header>
        <div class="about">
          <p class="text-caption">{t("askCard.title")}</p>
          <h2 title={about}>{about}</h2>
        </div>
        {#if exchange.threadId}
          {@const threadId = exchange.threadId}
          <button
            class="btn btn--ghost btn--icon btn--sm"
            aria-label={t("askCard.newTitle")}
            title={t("askCard.newTitle")}
            disabled={exchange.busy}
            onclick={startNew}><Plus size={16} /></button
          >
          <button
            class="btn btn--ghost btn--icon btn--sm"
            aria-label={t("askCard.open")}
            title={t("askCard.open")}
            onclick={() => openConversation(chats, notices, threadId)}><ArrowUpRight size={16} /></button
          >
        {/if}
        <button
          class="btn btn--ghost btn--icon btn--sm"
          aria-label={t("common.close")}
          title={t("common.close")}
          onclick={() => show(false)}><X size={16} /></button
        >
      </header>

      <div class="exchange" bind:this={body} aria-live="polite">
        {#each items as item (item.id)}
          {#if item.kind === "user"}
            <div class="mine">
              {#if item.text}<p>{item.text}</p>{/if}
              {#each item.files as file, i (i)}
                <span class="file"><Paperclip size={12} />{file}</span>
              {/each}
            </div>
          {:else if item.kind === "assistant" && said(item)}
            <div class="prose reply"><Markdown text={said(item)} /></div>
          {:else if item.kind === "error"}
            <p class="error-text">{item.message}</p>
          {:else if item.kind === "notice"}
            <p class="text-caption">{item.text}</p>
          {:else if item.kind === "held"}
            <p class="text-caption">{t("thread.held")}</p>
          {:else if item.kind === "stopped"}
            <p class="text-caption">{t("thread.stopped")}</p>
          {/if}
        {/each}

        {#if thinking}
          <p class="text-meta status"><span class="spinner"></span>{usingTool ? t("askCard.usingTool") : t("askCard.thinking")}</p>
        {/if}

        {#if exchange.asked}
          {@const asked = exchange.asked}
          {#if asksHere(asked.request)}
            {#key asked.interrupt_id}
              <ApprovalModal approval={asked} onanswer={(d) => void exchange.decide(asked.interrupt_id, d)} onhide={() => {}} />
            {/key}
          {:else}
            <p class="text-meta status">{t("askCard.waiting")}</p>
          {/if}
        {:else if choices.length}
          <div class="choices">
            {#each choices as choice (choice)}
              <button class="btn btn--neutral btn--sm" onclick={() => send(choice)}>{choice}</button>
            {/each}
          </div>
        {/if}

        {#if exchange.problem}<p class="error-text">{exchange.problem}</p>{/if}
      </div>

      <div class="box">
        <Composer
          bind:this={input}
          bind:text={question}
          bind:files
          busy={exchange.busy}
          running={false}
          compact
          commands={false}
          voice={false}
          placeholder={exchange.asked ? t("askCard.orWrite") : t("askCard.placeholder")}
          onsend={submit}
          onstop={() => {}}
          oncommand={() => {}}
        />
      </div>
    </div>
  </div>
{/if}

<style>
  /* Over the page, which keeps its size and every click but those on the tab and the panel. */
  .layer {
    position: absolute;
    inset: 0;
    overflow: hidden;
    pointer-events: none;
  }
  .tab,
  .panel {
    position: absolute;
    border: 1px solid var(--surface-glass-border);
    background: var(--surface-modal-bg);
    backdrop-filter: var(--surface-glass-blur);
  }
  .tab {
    top: 50%;
    right: 0;
    transform: translateY(-50%);
    display: flex;
    align-items: center;
    gap: 6px;
    /* As wide as the space pages leave beside their cards, whose right edge resizes them (docs/page-cards.md). */
    box-sizing: border-box;
    width: 16px;
    padding: 10px 0;
    border-right: 0;
    border-radius: var(--radius-sm) 0 0 var(--radius-sm);
    color: var(--color-text-muted);
    font: inherit;
    font-size: var(--font-size-xs);
    line-height: 1.2;
    writing-mode: vertical-rl;
    cursor: pointer;
    pointer-events: auto;
    transition: color 0.12s ease;
  }
  /* Room for a finger, where cards are moved and resized less. */
  @media (pointer: coarse) {
    .tab {
      width: 24px;
    }
  }
  .tab:hover {
    color: var(--color-text-primary);
  }
  .tab span {
    transform: rotate(180deg);
  }
  .tab.away {
    visibility: hidden;
  }
  /* The accent, as in the sidebar: it waits, nothing is wrong. */
  .dot {
    position: absolute;
    top: -3px;
    left: -3px;
    width: 8px;
    height: 8px;
    border-radius: var(--radius-full);
    background: var(--color-accent);
  }
  .panel {
    top: 8px;
    right: 8px;
    bottom: 8px;
    width: min(360px, calc(100% - 16px));
    display: flex;
    flex-direction: column;
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-modal);
    outline: none;
    transform: translateX(calc(100% + 16px));
    visibility: hidden;
    transition:
      transform 0.18s ease,
      visibility 0s 0.18s;
  }
  .panel.open {
    transform: none;
    visibility: visible;
    pointer-events: auto;
    transition: transform 0.18s ease;
  }
  @media (prefers-reduced-motion: reduce) {
    .panel,
    .panel.open {
      transition: none;
    }
  }
  header {
    display: flex;
    align-items: center;
    gap: 2px;
    padding: 10px 8px 8px 14px;
    border-bottom: 1px solid var(--color-border);
  }
  .about {
    flex: 1;
    min-width: 0;
  }
  .about h2 {
    margin: 0;
    font-size: var(--font-size-sm);
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .about p {
    margin: 0;
  }
  .exchange {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 12px 14px;
    font-size: var(--font-size-sm);
  }
  .exchange > :global(*) {
    flex: none;
  }
  .exchange p {
    margin: 0;
    overflow-wrap: anywhere;
  }
  .mine {
    align-self: flex-end;
    max-width: 88%;
    padding: 6px 10px;
    border-radius: var(--radius-md);
    background: color-mix(in srgb, var(--color-text-primary) 8%, transparent);
    overflow-wrap: anywhere;
  }
  .mine p {
    white-space: pre-wrap;
  }
  .file {
    display: flex;
    align-items: center;
    gap: 4px;
    font-size: var(--font-size-xs);
    color: var(--color-text-muted);
  }
  .file > :global(svg) {
    flex: none;
  }
  .reply {
    min-width: 0;
    overflow-wrap: anywhere;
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
  }
  .spinner {
    width: 12px;
    height: 12px;
    border-width: 2px;
  }
  .box {
    padding: 2px 10px 10px;
    border-top: 1px solid var(--color-border);
  }
</style>
