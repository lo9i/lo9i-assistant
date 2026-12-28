<script lang="ts">
  import ArrowUp from "@lucide/svelte/icons/arrow-up";
  import Mic from "@lucide/svelte/icons/mic";
  import Paperclip from "@lucide/svelte/icons/paperclip";
  import Phone from "@lucide/svelte/icons/phone";
  import PhoneOff from "@lucide/svelte/icons/phone-off";
  import Square from "@lucide/svelte/icons/square";
  import X from "@lucide/svelte/icons/x";
  import { commandText, offered, parse, takesArgument, type Command } from "$lib/chat/commands";
  import { onEdgeLine, step } from "$lib/chat/history";
  import { pastedFiles } from "$lib/chat/pasted";
  import { useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { Recorder } from "$lib/microphone.svelte";

  type Props = {
    /** What was sent last isn't done: with no reply `running` to queue behind, the box keeps what's in it until it is. */
    busy: boolean;
    running: boolean;
    onsend: (text: string, files: File[]) => void;
    onstop: () => void;
    /** A slash command other than /attach, which the composer handles itself. */
    oncommand: (name: string, arg: string) => void;
    /** Lets the page put text in the box, such as a suggested prompt. */
    text?: string;
    /** Files waiting to be sent; the page adds the ones dropped on the chat. */
    files?: File[];
    /** The messages sent in this conversation, oldest first, for Up and Down. */
    sent?: string[];
    /** Commands installed plugins add, such as /claude. */
    extra?: Command[];
    /** The agent the conversation is handed to works on the last message: what's typed and attached goes to it meanwhile. */
    onqueue?: (text: string, files: File[]) => void;
    steering?: { agent: string; onsteer: (text: string, files: File[]) => void } | null;
    /** The conversation is handed to an agent (/claude), working or not. */
    handedOff?: boolean;
    /** A small box among others (a card's): tighter, and not taking the focus when it shows. */
    compact?: boolean;
    /** The live voice call button (core/voice/): `on` while a call is on here; not `ready` without an OpenAI key, which
     * its title says. */
    call?: { on: boolean; ready: boolean; onpress: () => void } | null;
    /** Instead of the usual one, as a box written to someone else (a coding agent beside the conversation). */
    placeholder?: string;
    /** Slash commands are offered and run; off where they don't apply (a coding agent's box). */
    commands?: boolean;
    /** The microphone, for a voice message. */
    voice?: boolean;
    /** Takes the focus when it shows; off for a box beside the conversation's (a coding agent's), which keeps it. */
    autofocus?: boolean;
  };
  let {
    busy,
    running,
    onsend,
    onstop,
    oncommand,
    text = $bindable(""),
    files = $bindable([]),
    sent = [],
    extra = [],
    steering = null,
    handedOff = false,
    compact = false,
    onqueue,
    call = null,
    placeholder = "",
    commands = true,
    voice = true,
    autofocus = !compact,
  }: Props = $props();
  // The sent message shown (an index into `sent`), and what was being typed before Up.
  let recalled = $state<number | null>(null);
  let typed = "";

  const { notices } = useDaemon();
  const recorder = new Recorder();
  let now = $state(Date.now());
  let highlight = $state(0);
  let picker = $state<HTMLInputElement>();
  let box = $state<HTMLTextAreaElement>();
  let list = $state<HTMLUListElement>();
  const menu = $derived(commands ? offered(text, extra) : []);
  const chosen = $derived(menu[Math.min(highlight, menu.length - 1)]);
  const previews = $derived(files.map((file) => (file.type.startsWith("image/") ? URL.createObjectURL(file) : null)));

  $effect(() => () => previews.forEach((url) => url && URL.revokeObjectURL(url)));

  export function focus(): void {
    box?.focus();
  }

  function type(value: string): void {
    text = value;
    highlight = 0;
    recalled = null;
  }

  /** Up or Down from the box's first or last line: an earlier or later sent message. */
  function recall(e: KeyboardEvent, direction: -1 | 1): boolean {
    const caret = (e.currentTarget as HTMLTextAreaElement).selectionStart;
    if (!onEdgeLine(text, caret, direction) || (direction === 1 && recalled === null)) return false;
    if (recalled === null) typed = text;
    const next = step(sent.length, recalled, direction);
    text = next === null ? typed : sent[next];
    recalled = next;
    return true;
  }

  function run(name: string, arg: string): void {
    type("");
    if (name === "/attach") picker?.click();
    else oncommand(name, arg);
  }

  /** Fills in the command, or runs it when it needs nothing more. */
  function pick(command: Command): void {
    if (takesArgument(command)) type(command.name + " ");
    else run(command.name, "");
    box?.focus();
  }

  const hasMessage = $derived(text.trim() !== "" || files.length > 0);

  function submit(): void {
    const command = commands ? parse(text) : null;
    if (command !== null) {
      if (chosen && chosen.name !== command.name) pick(chosen);
      else run(command.name, command.arg);
      return;
    }
    if (!hasMessage || (busy && !running)) return;
    // While a reply runs, this page's or one started elsewhere, the message waits in the conversation's queue and goes
    // out when it's done.
    if (running && !steering) {
      onqueue?.(text.trim(), files);
      type("");
      files = [];
      return;
    }
    // While the agent works it gets the message; what it can't take now waits in the queue (ChatPanel's steer).
    if (steering) steering.onsteer(text.trim(), files);
    else onsend(text.trim(), files);
    type("");
    files = [];
  }

  // The menu scrolls when more commands match than fit; keep the highlighted one in view.
  $effect(() => {
    void chosen;
    list?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  });

  // The elapsed time shown while recording.
  $effect(() => {
    if (!recorder.recording) return;
    const timer = setInterval(() => (now = Date.now()), 250);
    return () => clearInterval(timer);
  });
  const elapsed = $derived.by(() => {
    const seconds = Math.max(0, Math.floor((now - recorder.startedAt) / 1000));
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  });

  async function record(): Promise<void> {
    try {
      await recorder.start();
      now = Date.now();
    } catch (e) {
      notices.report(e);
    }
  }

  /** A voice message is sent as soon as recording stops, with any text and files waiting in the box. */
  async function sendRecording(): Promise<void> {
    const voice = await recorder.stop();
    if (busy) return notices.notify(t("composer.waitToRecord"), "warning");
    onsend(text.trim(), [...files, voice]);
    type("");
    files = [];
  }

  /** Up, Down, Tab and Esc while the command menu is open. */
  function menuKey(e: KeyboardEvent): boolean {
    const moves: Record<string, number> = { ArrowUp: -1, ArrowDown: 1 };
    if (e.key in moves) highlight = (highlight + moves[e.key] + menu.length) % menu.length;
    else if (e.key === "Tab" && chosen) type(chosen.name + (takesArgument(chosen) ? " " : ""));
    else if (e.key === "Escape") type("");
    else return false;
    e.preventDefault();
    return true;
  }

  function onkeydown(e: KeyboardEvent): void {
    if (menu.length && menuKey(e)) return;
    const arrows: Record<string, -1 | 1> = { ArrowUp: -1, ArrowDown: 1 };
    if (e.key in arrows && !e.shiftKey && recall(e, arrows[e.key])) {
      e.preventDefault();
      return;
    }
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      submit();
    } else if (e.key === "Escape" && running) {
      // Taken: it stops the reply, nothing else (such as restoring a conversation shown full screen).
      e.preventDefault();
      onstop();
    }
  }

  function onpaste(e: ClipboardEvent): void {
    const pasted = e.clipboardData ? pastedFiles(e.clipboardData) : [];
    if (pasted.length === 0) return;
    e.preventDefault();
    files = [...files, ...pasted];
  }
</script>

<div class="dock" class:compact>
  {#if menu.length}
    <ul class="menu surface--popover" role="listbox" aria-label={t("composer.commands")} bind:this={list}>
      {#each menu as command (command.name)}
        <li
          role="option"
          aria-selected={command === chosen}
          class:active={command === chosen}
          onmousedown={(e) => {
            e.preventDefault();
            pick(command);
          }}
        >
          <code>{command.usage}</code>
          <span class="text-caption">{commandText(command)}</span>
        </li>
      {/each}
    </ul>
  {/if}
  {#if files.length}
    <div class="attachments">
      {#each files as file, i (i)}
        <div class="chip">
          {#if previews[i]}<img src={previews[i]} alt="" />{:else}<span class="doc"><Paperclip size={14} /></span>{/if}
          <span class="chip-name">{file.name}</span>
          <button aria-label={t("composer.remove", { name: file.name })} onclick={() => (files = files.filter((_, j) => j !== i))}>
            <X size={12} />
          </button>
        </div>
      {/each}
    </div>
  {/if}
  <div class="composer" class:multiline={text.includes("\n") || text.length > 80} class:agent={handedOff}>
    <button class="lead" aria-label={t("composer.attach")} title={t("composer.attach")} onclick={() => picker?.click()}>
      <Paperclip size={16} />
    </button>
    <input
      bind:this={picker}
      type="file"
      multiple
      hidden
      onchange={(e) => {
        files = [...files, ...Array.from(e.currentTarget.files ?? [])];
        e.currentTarget.value = "";
      }}
    />
    {#if recorder.recording}
      <div class="recording" role="status">
        <span class="dot"></span>{t("composer.recording", { elapsed })}
        <button class="lead" aria-label={t("composer.cancelRecording")} title={t("common.cancel")} onclick={() => recorder.cancel()}
          ><X size={16} /></button
        >
      </div>
    {:else}
      <!-- svelte-ignore a11y_autofocus -->
      <textarea
        bind:this={box}
        value={text}
        placeholder={placeholder || (steering ? t("composer.steerPlaceholder", { agent: steering.agent }) : t("composer.placeholder"))}
        rows={1}
        oninput={(e) => type(e.currentTarget.value)}
        {onkeydown}
        {onpaste}
        {autofocus}></textarea>
    {/if}
    {#if call && !recorder.recording}
      <button
        class="lead call"
        class:on={call.on}
        class:off={!call.ready}
        aria-pressed={call.on}
        aria-label={call.on ? t("voiceCall.end") : t("voiceCall.start")}
        title={call.on ? t("voiceCall.end") : call.ready ? t("voiceCall.startHint") : t("voiceCall.needsKeyHint")}
        onclick={call.onpress}
      >
        {#if call.on}<PhoneOff size={16} />{:else}<Phone size={16} />{/if}
      </button>
    {/if}
    {#if recorder.recording}
      <button class="send" aria-label={t("composer.sendVoice")} title={t("composer.sendVoice")} onclick={sendRecording}>
        <ArrowUp size={14} />
      </button>
    {:else if running}
      {#if steering && hasMessage}
        <button
          class="send"
          aria-label={t("composer.sendTo", { agent: steering.agent })}
          title={t("composer.sendToWhileWorking", { agent: steering.agent })}
          onclick={submit}
        >
          <ArrowUp size={14} />
        </button>
      {:else if hasMessage && onqueue}
        <button class="send" aria-label={t("composer.queue")} title={t("composer.queueHint")} onclick={submit}>
          <ArrowUp size={14} />
        </button>
      {/if}
      <button class="send" aria-label={t("composer.stop")} title={t("composer.stopHint")} onclick={onstop}
        ><Square size={12} fill="currentColor" /></button
      >
    {:else}
      {#if voice}
        <button class="lead" aria-label={t("composer.record")} title={t("composer.record")} onclick={record}>
          <Mic size={16} />
        </button>
      {/if}
      <button class="send" aria-label={t("composer.send")} onclick={submit} disabled={!hasMessage || busy}>
        <ArrowUp size={14} />
      </button>
    {/if}
  </div>
</div>

<style>
  .dock {
    position: relative;
    /* Little below: the status bar follows right under it. */
    padding: 8px 16px 2px 16px;
  }
  .dock.compact {
    padding: 6px 0 0;
  }
  .composer {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 3px 6px 3px 8px;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-full);
    background: var(--color-bg-hover-ghost);
    transition: border-color 0.12s ease;
  }
  .composer.multiline {
    border-radius: 16px;
    align-items: flex-end;
  }
  .composer:focus-within {
    border-color: color-mix(in srgb, var(--glow) 70%, transparent);
  }
  /* While the conversation is handed to an agent, as its name in the status bar (AgentStatus). */
  .composer.agent,
  .composer.agent:focus-within {
    border-color: var(--color-agent);
  }
  .lead {
    display: grid;
    place-items: center;
    flex: none;
    width: 30px;
    height: 30px;
    border: 0;
    border-radius: 50%;
    background: none;
    color: var(--color-text-faint);
    cursor: pointer;
  }
  .lead:hover {
    color: var(--color-text-primary);
  }
  /* A call on: the button hangs up, in the colour of stopping. */
  .call.on {
    color: #fff;
    background: var(--color-danger);
  }
  /* No OpenAI key yet: pressing it says where to add one. */
  .call.off {
    opacity: 0.55;
  }
  .recording {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 4px;
    font-size: 0.92rem;
    font-variant-numeric: tabular-nums;
  }
  .recording .lead {
    margin-left: auto;
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--color-danger);
    animation: pulse 1.2s ease-in-out infinite;
  }
  @keyframes pulse {
    50% {
      opacity: 0.3;
    }
  }
  textarea {
    flex: 1;
    border: 0;
    outline: none;
    resize: none;
    background: transparent;
    font-size: 0.92rem;
    line-height: 1.4;
    padding: 4px;
    max-height: 140px;
    field-sizing: content;
  }
  textarea::placeholder {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .send {
    display: grid;
    place-items: center;
    flex: none;
    width: 30px;
    height: 30px;
    border: 0;
    border-radius: 50%;
    background: var(--color-action-primary);
    color: var(--color-action-on-primary);
    cursor: pointer;
    transition: transform 0.12s ease;
  }
  .send:hover:not(:disabled) {
    transform: scale(1.05);
  }
  .send:disabled {
    opacity: 0.45;
    cursor: default;
  }
  .menu {
    position: absolute;
    left: 16px;
    right: 16px;
    bottom: calc(100% - 4px);
    z-index: var(--z-popover);
    list-style: none;
    margin: 0;
    padding: 4px;
    max-height: min(50vh, 420px);
    overflow-y: auto;
  }
  .menu li {
    display: flex;
    align-items: baseline;
    gap: 12px;
    padding: 8px 10px;
    border-radius: var(--radius-sm);
    cursor: pointer;
  }
  .menu li.active {
    background: var(--color-bg-hover-ghost);
  }
  .menu code {
    min-width: 140px;
    font-size: var(--font-size-sm);
  }
  .attachments {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 8px;
  }
  .chip {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 4px 8px 4px 4px;
    border-radius: var(--radius-md);
    border: 1px solid var(--color-border);
    background: var(--color-bg-hover-ghost);
  }
  .chip img,
  .doc {
    width: 38px;
    height: 38px;
    border-radius: var(--radius-sm);
    object-fit: cover;
  }
  .doc {
    display: grid;
    place-items: center;
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-muted);
  }
  .chip-name {
    max-width: 200px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: var(--font-size-xs);
    font-weight: 500;
  }
  .chip button {
    display: grid;
    place-items: center;
    width: 20px;
    height: 20px;
    border: 0;
    border-radius: 50%;
    background: var(--color-bg-hover-ghost);
    color: var(--color-text-muted);
    cursor: pointer;
  }
</style>
