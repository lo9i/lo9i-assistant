<script lang="ts">
  import type { ReceivedMessage } from "$lib/api/types";
  import { describe } from "$lib/notices";
  import { t } from "$lib/i18n.svelte";
  import Part from "./Part.svelte";
  import SideSheet from "./SideSheet.svelte";

  type Props = {
    /** The message as the model received it; null when the conversation doesn't hold it yet. */
    load: () => Promise<ReceivedMessage | null>;
    onclose: () => void;
  };
  let { load, onclose }: Props = $props();

  let message = $state<ReceivedMessage | null>(null);
  // Not saved yet is a state, not a fault: shown plainly. An error the daemon gave is a fault.
  let unsaved = $state(false);
  let problem = $state("");
  const files = $derived(message?.files ?? []);
  $effect(() => {
    load().then(
      (found) => (found ? (message = found) : (unsaved = true)),
      (e: unknown) => (problem = describe(e)),
    );
  });
</script>

<SideSheet title={t("context.messageTitle")} description={message?.header} {onclose}>
  {#if problem}
    <p class="error-text">{problem}</p>
  {:else if unsaved}
    <p class="text-meta">{t("context.notSaved")}</p>
  {:else if message}
    <Part label={t("context.text")} open text={message.text} />
    {#each message.notes as note, i (i)}
      <Part label={t("context.note")} meta={note.split("\n")[0].replace(/^#+\s*/, "")} open text={note} />
    {/each}
    {#each message.outside as data, i (i)}
      <Part label={t("context.outside")} meta={data.source} open text={data.text} />
    {/each}
    {#each message.sent as sent, i (i)}
      <Part label={t("context.sent")} text={sent} />
    {/each}
    {#if files.length}
      <Part label={t("context.files")} meta={String(files.length)} text={files.join("\n")} />
    {/if}
    <Part label={t("context.raw")} text={message.raw} />
  {:else}
    <p class="text-meta">{t("common.loading")}</p>
  {/if}
</SideSheet>
