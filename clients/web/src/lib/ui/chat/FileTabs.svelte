<script lang="ts">
  import type { Snippet } from "svelte";
  import { detailTabs, type OpenFile } from "$lib/chat/detailTabs.svelte";
  import { followWork } from "$lib/chat/folderWork";
  import { useDaemon } from "$lib/daemon.svelte";
  import UnsavedGuard from "$lib/ui/UnsavedGuard.svelte";
  import AttachmentView from "./attachments/AttachmentView.svelte";
  import FolderFile from "./folder/FolderFile.svelte";

  // What the files' tabs show in the chat's place: a file of the folder panel, or one attached in the conversation. Each stays while another tab shows, with its edits and its place; the
  // one shown is read again as an agent works in the conversation. Leaving the page asks first while any has edits not saved.
  type Props = {
    threadId: string;
    files: OpenFile[];
    /** The tab shown, a file's or not. */
    shown: string | null;
    /** A file was saved or deleted. */
    onchanged: () => void;
  };
  let { threadId, files, shown, onchanged }: Props = $props();
  const { client, hub } = useDaemon();
  const open = $state<Record<string, FolderFile | undefined>>({});
  const attached = $state<Record<string, AttachmentView | undefined>>({});
  let unsaved = $state<Record<string, boolean>>({});
  const edited = $derived(files.filter((file) => unsaved[file.key]));

  $effect(() => {
    const stop = followWork(hub, threadId, refresh);
    const stopReconnect = hub.onReconnect(refresh);
    return () => {
      stop();
      stopReconnect();
    };
  });

  /** The file shown, read again. */
  export function refresh(): void {
    if (shown) void open[shown]?.refresh();
  }

  /** The size and buttons of the one shown, for the strip of tabs; none while no file shows. */
  export function actions(): Snippet | undefined {
    return shown ? (open[shown] ?? attached[shown])?.actions() : undefined;
  }

  /** Closes a file's tab; one with edits not saved shows, and asks first. */
  export function close(key: string): void {
    if (unsaved[key]) detailTabs.show(threadId, key);
    const shut = () => detailTabs.close(threadId, key);
    const file = open[key];
    if (file) file.leave(shut);
    else shut();
  }

  function deleted(key: string): void {
    detailTabs.close(threadId, key);
    onchanged();
  }
</script>

{#each files as file (file.key)}
  <div class="detail" class:behind={file.key !== shown} role="tabpanel" aria-label={file.title}>
    {#if file.kind === "attachment"}
      <AttachmentView bind:this={attached[file.key]} file={file.file} hidden={file.key !== shown} />
    {:else}
      <FolderFile
        bind:this={open[file.key]}
        bind:unsaved={() => unsaved[file.key] ?? false, (is) => (unsaved[file.key] = is)}
        shown={file.folder === "~" ? client.folders.home() : client.folders.at(file.folder)}
        folder={file.folder}
        path={file.path}
        hidden={file.key !== shown}
        onsaved={onchanged}
        ondeleted={() => deleted(file.key)}
      />
    {/if}
  </div>
{/each}

<UnsavedGuard unsaved={edited.length > 0} name={edited.map((file) => file.title).join(", ")} onleave={() => (unsaved = {})} />

<style>
  /* Over the chat, as a background item's detail (BackgroundDetail). */
  .detail {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    padding: 12px 16px;
  }
  .detail.behind {
    visibility: hidden;
  }
</style>
