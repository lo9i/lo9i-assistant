<script lang="ts">
  import type { ApprovalRequired, Decision } from "$lib/api/types";
  import { approvalAbout, approvalTitle, aroundMatched, summaryLabel } from "$lib/chat/asked";
  import { t } from "$lib/i18n.svelte";
  import { inlineDialogs } from "../inlineDialogs";
  import Modal from "../Modal.svelte";
  import PluginOfferModal from "./PluginOfferModal.svelte";
  import PluginSetupModal from "./PluginSetupModal.svelte";
  import FormModal from "./FormModal.svelte";
  import QuestionModal from "./QuestionModal.svelte";

  // What the run waits for: an approval, a question with options, a plugin to install or to set up, or a server's form.
  // Only its buttons answer it. Esc, the scrim and × hide it (`onhide`), and the run goes on waiting: hidden, it stays
  // as it was, with what was typed in it, until it's shown again.
  type Props = { approval: ApprovalRequired; onanswer: (d: Decision) => void; onhide: () => void; hidden?: boolean };
  let { approval, onanswer, onhide, hidden = false }: Props = $props();
  let reason = $state("");
  // In place it mustn't take the focus from what the user is typing around it.
  const focused = !inlineDialogs();
  const request = $derived(approval.request);
  // An MCP tool's call comes in words (core/mcp/described.py): its title and why it asks, then what it does.
  const call = $derived(request.call);
  // Any other call in plain words (core/tools/summary.py), titled by what it does, then what it's for and why it asks
  // (`purpose`, `flagged`, both in the user's words already); the request's own reason is in English, so it isn't
  // shown. An action whose title doesn't say it all is described under it (`approvalAbout`). A call given nothing has no `command`, so no details to fold away.
  const summary = $derived(call ? undefined : request.summary);
  const title = $derived(approvalTitle(request));
  const why = $derived(
    call
      ? t(call.why === "asks_first" ? "chat.asksFirstCall" : "chat.untrustedCall", { server: call.server })
      : summary
        ? approvalAbout(request)
        : request.reason
          ? String(request.reason)
          : undefined,
  );
  const reject = () => onanswer({ approved: false, reason: reason.trim() || null });
</script>

{#if request.kind === "question"}
  <QuestionModal question={approval} {onanswer} {onhide} {hidden} />
{:else if request.kind === "form"}
  <FormModal form={approval} {onanswer} {onhide} {hidden} />
{:else if request.kind === "plugin"}
  <PluginOfferModal offer={approval} {onanswer} {onhide} {hidden} />
{:else if request.kind === "plugin_setup" && request.server}
  <PluginSetupModal server={request.server} settings ondone={() => onanswer({ done: true })} {onhide} {hidden} />
{:else}
  <Modal {title} description={why} onclose={onhide} closeLabel={t("pending.hide")} {hidden} width={620}>
    {#if call}
      {#if call.does}<p>{call.does}</p>{/if}
      {#if call.arguments.length}
        <dl class="arguments">
          {#each call.arguments as argument (argument.name)}
            <dt>
              <code>{argument.name}</code>
              {#if argument.about}<span class="text-caption">{argument.about}</span>{/if}
            </dt>
            <dd>{argument.value}</dd>
          {/each}
        </dl>
      {:else}
        <p class="text-caption">{t("chat.noArguments")}</p>
      {/if}
    {:else if summary && (summary.purpose || summary.flagged || summary.lines.length)}
      <dl class="summary">
        {#if summary.purpose}
          <dt class="text-caption">{t("approval.purpose")}</dt>
          <dd class="purpose">{summary.purpose}</dd>
        {/if}
        {#if summary.flagged}
          <dt class="text-caption">{t("approval.flagged")}</dt>
          <dd class="flagged">
            {#if summary.matched}
              {t("approval.flaggedPart", { reason: summary.flagged })} <code>{summary.matched.text}</code>
            {:else}
              {summary.flagged}
            {/if}
          </dd>
        {/if}
        {#each summary.lines as line, i (i)}
          <dt class="text-caption">{summaryLabel(line)}</dt>
          {#if line.label === "command" && summary.matched}
            {@const [before, part, after] = aroundMatched(line.value, summary.matched)}
            <dd class="command">{before}<mark>{part}</mark>{after}</dd>
          {:else}
            <dd class:command={line.label === "command"}>{line.value}</dd>
          {/if}
        {/each}
      </dl>
    {/if}
    {#if call || summary}
      {#if request.command}
        <details>
          <summary class="text-caption">{t("approval.details")}</summary>
          <pre>{request.command}</pre>
        </details>
      {/if}
    {:else}
      <pre>{request.command ?? JSON.stringify(request, null, 2)}</pre>
    {/if}
    {#snippet footer()}
      <div class="answer">
        <input
          class="input"
          placeholder={t("chat.rejectReason")}
          aria-label={t("chat.rejectReason")}
          bind:value={reason}
          onkeydown={(e) => e.key === "Enter" && reject()}
        />
        <button class="btn btn--danger" onclick={reject}>{t("chat.reject")}</button>
        {#if !request.tainted}
          <button class="btn btn--neutral" onclick={() => onanswer({ approved: true, reason: null, session: true })}
            >{t("chat.approveSession")}</button
          >
        {/if}
        <!-- svelte-ignore a11y_autofocus -->
        <button class="btn btn--primary" onclick={() => onanswer({ approved: true, reason: null })} autofocus={focused}
          >{t("chat.approve")}</button
        >
      </div>
    {/snippet}
  </Modal>
{/if}

<style>
  p {
    margin: 0;
  }
  dl {
    display: grid;
    gap: 10px;
    margin: 0;
  }
  .summary {
    grid-template-columns: max-content minmax(0, 1fr);
    gap: 6px 14px;
    align-items: baseline;
  }
  .summary dd {
    margin: 0;
  }
  .summary dd.purpose {
    font-weight: 600;
  }
  .summary dd.flagged {
    color: var(--color-warn);
  }
  .summary dd code {
    font-size: var(--font-size-sm);
  }
  mark {
    border-radius: 3px;
    background: color-mix(in srgb, var(--color-warn) 28%, transparent);
    color: inherit;
  }
  .summary dd.command {
    font-family: var(--font-mono);
    font-size: var(--font-size-sm);
  }
  .answer {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 8px;
    width: 100%;
  }
  .answer .input {
    flex: 1 1 140px;
    min-width: 0;
  }
  dt {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 2px 8px;
  }
  dd {
    margin: 2px 0 0;
    white-space: pre-wrap;
    word-break: break-word;
  }
  summary {
    cursor: pointer;
  }
  details pre {
    margin-top: 6px;
  }
</style>
