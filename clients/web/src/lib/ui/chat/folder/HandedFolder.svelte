<script lang="ts">
  import Check from "@lucide/svelte/icons/check";
  import Copy from "@lucide/svelte/icons/copy";
  import Eye from "@lucide/svelte/icons/eye";
  import EyeOff from "@lucide/svelte/icons/eye-off";
  import FolderIcon from "@lucide/svelte/icons/folder";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import { tick, untrack } from "svelte";
  import { DaemonUnavailableError } from "$lib/api/errors";
  import type { FolderChanges, Handoff, Pasted } from "$lib/api/types";
  import { ChangeMarks } from "$lib/chat/folderChanges";
  import { fileTab, pathIn, type FileTab } from "$lib/chat/detailTabs.svelte";
  import { FolderTree, fullPath, type Listing } from "$lib/chat/folderTree.svelte";
  import { followWork } from "$lib/chat/folderWork";
  import { clipboardShortcut } from "$lib/chat/treeKeys";
  import { useDaemon } from "$lib/daemon.svelte";
  import { unsavedEdits } from "$lib/editor/unsavedEdits";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import UnsavedGuard from "$lib/ui/UnsavedGuard.svelte";
  import ChangedFiles from "./ChangedFiles.svelte";
  import FolderFile from "./FolderFile.svelte";
  import KeyedTree from "./KeyedTree.svelte";

  // Beside a conversation handed to an agent (/claude): the folder it works in, as a tree opened a folder at a time
  // (what git says was deleted shown where it was), and what git says changed there at the top. A file picked
  // opens as a tab in the chat's place (`onopen`, ui/chat/FileTabs.svelte). It follows the agent's work: each
  // step it reports and its end (`agent_task_progress`, `agent_finished`) list the folder and its changes again
  // (followWork), in one request (ShownFolder.refresh) that asks git once. Beside any other conversation (no `handoff`): the
  // user's home folder, the same way but without changes, read again only when asked. A plugin's page
  // shows a folder of its own choosing (`folder`, ui/pages/FolderPanel.svelte), with its changes, read again when asked.
  // There, with no tabs, a file shows in the tree's place (`picked`, FolderFile.svelte); going to another, back to the
  // tree or out of the page asks first while it has edits not saved.
  const COPIED_MS = 1500;

  // `picked` is the file shown here, which a page's panel gives more room; `hidden` while another tab of the side panel
  // shows, which keeps what's open here.
  type Props = {
    threadId: string;
    handoff: Handoff | null;
    /** A folder shown by its full path, whatever the conversation. */
    folder?: string;
    /** The file to open first. */
    open?: string | null;
    picked?: string | null;
    hidden?: boolean;
    /** Opens a file somewhere else than here. */
    onopen?: (file: FileTab) => void;
    /** Refresh was pressed: what it opened there is read again too. */
    onrefresh?: () => void;
    /** The tab shown in the chat's place, whose file the tree marks. */
    current?: string | null;
  };
  let {
    threadId,
    handoff,
    folder,
    open = null,
    picked = $bindable(null),
    hidden = false,
    onopen,
    onrefresh,
    current = null,
  }: Props = $props();
  const { client, hub, notices } = useDaemon();

  // Hidden files and folders (named with a dot) are left out until the user asks for them; read when each folder is
  // listed, so switching lists the tree again rather than making a new one.
  let showHidden = $state(false);
  const hiddenLabel = $derived(showHidden ? t("handedFolder.hideHidden") : t("handedFolder.showHidden"));

  const shown = $derived(
    folder !== undefined ? client.folders.at(folder) : handoff ? client.folders.handed(threadId) : client.folders.home(),
  );
  const hasChanges = $derived(folder !== undefined || handoff !== null);
  // The folder shown, "~" for the home folder: what its edits not saved are kept by.
  const place = $derived(folder ?? handoff?.folder ?? "~");
  // A new tree for another conversation or folder, not when the same handoff is read again.
  const showing = $derived(`${threadId}\n${place}`);
  const tree = $derived.by(() => {
    void showing;
    const from = untrack(() => shown);
    return new FolderTree((path) => from.contents(path, showHidden));
  });
  // The folder's full path as the daemon read it (links followed), which every entry's path is relative to; the path
  // copied last, marked done for a moment.
  const root = $derived.by(() => {
    const top = tree.listings[""];
    return top && "contents" in top ? top.contents.root : "";
  });
  const marked = $derived(pathIn(root, current));
  let copied = $state<string | null>(null);
  // The row the keyboard is on (KeyedTree.svelte), apart from the file opened; null until one is reached.
  let cursor = $state<string | null>(null);
  let keys = $state<KeyedTree>();
  let copiedTimer: ReturnType<typeof setTimeout> | undefined;
  const rootCopyLabel = $derived(copied === "" ? t("handedFolder.copiedPath") : t("handedFolder.copyFolderPath"));
  // What git says changed, read with the folders; the error, when reading them failed (not for a daemon away, which
  // the app says everywhere).
  let changes = $state<FolderChanges>();
  let changesError = $state<string | null>(null);
  const marks = $derived(new ChangeMarks((hasChanges && changes?.changes) || []));
  let refreshing = $state(false);
  // The file shown here, and whether it has edits not saved.
  let file = $state<FolderFile>();
  let unsaved = $state(false);

  $effect(() => {
    void tree;
    untrack(() => void start());
  });

  /** The folder from its top; where files show here, on the one `open` names, or on one with edits left (unsavedEdits). */
  async function start(): Promise<void> {
    cursor = null;
    picked = onopen ? null : (open ?? unsavedEdits.of(place)?.path ?? null);
    await refreshTree();
  }

  /** Goes on with `act`, asking first when it would lose edits. */
  export function leave(act: () => void): void {
    if (file) file.leave(act);
    else act();
  }

  $effect(() => {
    const stop = handoff !== null && folder === undefined ? followWork(hub, threadId, () => void refresh()) : () => {};
    const stopReconnect = hub.onReconnect(() => void refresh());
    return () => {
      stop();
      stopReconnect();
    };
  });

  /** The folder, its changes and the file shown, read again. */
  async function refresh(): Promise<void> {
    await Promise.all([refreshTree(), file?.refresh()]);
  }

  /** The folder and its changes, read again. */
  export async function refreshTree(): Promise<void> {
    refreshing = true;
    await tree.refresh(hasChanges ? readTogether : undefined);
    refreshing = false;
  }

  /** The open folders and what changed, together. */
  async function readTogether(paths: string[]): Promise<Record<string, Listing>> {
    try {
      const found = await shown.refresh(paths, showHidden);
      [changes, changesError] = [found.changes, null];
      return Object.fromEntries(found.folders.map((f) => [f.path, f.contents ? { contents: f.contents } : { error: f.error }]));
    } catch (e) {
      if (!(e instanceof DaemonUnavailableError)) changesError = describe(e);
      throw e;
    }
  }

  /** Copies the full path of `path` ("" for the folder itself) to the clipboard, marking it copied for a moment. */
  async function copyPath(path: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(fullPath(root, path));
    } catch (e) {
      notices.report(e);
      return;
    }
    copied = path;
    clearTimeout(copiedTimer);
    copiedTimer = setTimeout(() => (copied = null), COPIED_MS);
  }

  /** The clipboard shortcuts on the row the keyboard is on (lib/chat/treeKeys.ts); whether `event` was one. */
  function shortcut(event: KeyboardEvent): boolean {
    const shortcut = clipboardShortcut(event);
    if (!shortcut) return false;
    event.preventDefault();
    if (shortcut === "paste") void pasteInto(cursor ?? "");
    else if (cursor !== null) void (shortcut === "copyPath" ? copyPath(cursor) : copyFile(cursor));
    return true;
  }

  /** The cursor on `path`, its row focused; after a tick, as the tree shows again when a file was open. */
  async function focusRow(path: string | null): Promise<void> {
    await tick();
    await keys?.focusRow(path);
  }

  /** Back from a file to the tree, the keyboard where it was. */
  function backToTree(): void {
    leave(() => {
      picked = null;
      void focusRow(cursor);
    });
  }

  /** Puts the file or folder itself on the Mac's clipboard, as Finder's Copy does, to paste in Finder. */
  async function copyFile(path: string): Promise<void> {
    try {
      await shown.copy(path);
    } catch (e) {
      notices.report(e);
      return;
    }
    notices.notify(t("handedFolder.copiedFile", { name: lastPart(path) }));
  }

  /** Copies the files on the Mac's clipboard into the folder at `path`, or the one holding the file there, as
   * Finder's Paste does; then shows them, the first one picked by the keyboard. */
  async function pasteInto(path: string): Promise<void> {
    let pasted: Pasted;
    try {
      pasted = await shown.paste(path);
    } catch (e) {
      notices.report(e);
      return;
    }
    if (!pasted.paths.length) return notices.notify(t("handedFolder.nothingToPaste"));
    await refresh();
    if (pasted.folder && !tree.opened[pasted.folder]) await tree.toggle(pasted.folder);
    await focusRow(pasted.paths[0]);
    const many = pasted.paths.length > 1;
    notices.notify(
      many
        ? t("handedFolder.pastedMany", { count: pasted.paths.length })
        : t("handedFolder.pastedOne", { name: lastPart(pasted.paths[0]) }),
    );
  }

  function refreshPressed(): void {
    void refresh();
    onrefresh?.();
  }

  function toggleHidden(): void {
    showHidden = !showHidden;
    void refresh();
  }

  function pick(path: string): void {
    if (onopen) onopen(fileTab(place, root, path));
    else picked = path;
  }

  function deleted(): void {
    picked = null;
    void refreshTree();
  }

  function lastPart(path: string): string {
    return path.split("/").filter(Boolean).pop() ?? path;
  }
</script>

<div class="files" {hidden}>
  <div class="bar">
    <FolderIcon size={14} />
    {#if place !== "~"}
      <span class="folder" title={place}>{lastPart(place)}</span>
    {:else}
      <span class="folder" title="~">{t("handedFolder.home")}</span>
    {/if}
    <button
      class="btn btn--ghost btn--icon"
      class:copied={copied === ""}
      title={rootCopyLabel}
      aria-label={rootCopyLabel}
      disabled={!root}
      onclick={() => void copyPath("")}
      >{#if copied === ""}<Check size={14} />{:else}<Copy size={14} />{/if}</button
    >
    <button
      class="btn btn--ghost btn--icon"
      class:spinning={refreshing}
      title={t("common.refresh")}
      aria-label={t("common.refresh")}
      onclick={refreshPressed}><RefreshCw size={14} /></button
    >
    <button class="btn btn--ghost btn--icon" title={hiddenLabel} aria-label={hiddenLabel} aria-pressed={showHidden} onclick={toggleHidden}
      >{#if showHidden}<EyeOff size={14} />{:else}<Eye size={14} />{/if}</button
    >
  </div>
  {#if picked !== null}
    {@const path = picked}
    {#key `${showing}\n${path}`}
      <FolderFile
        bind:this={file}
        bind:unsaved
        {shown}
        folder={place}
        {path}
        onback={backToTree}
        onsaved={() => void refreshTree()}
        ondeleted={deleted}
      />
    {/key}
  {:else}
    {#if hasChanges}<ChangedFiles {changes} error={changesError} picked={marked} onpick={pick} />{/if}
    <div class="tree">
      <KeyedTree
        bind:this={keys}
        bind:cursor
        {tree}
        {marks}
        picked={marked}
        onpick={pick}
        oncopy={root ? (path) => void copyPath(path) : undefined}
        {copied}
        onkey={shortcut}
      />
    </div>
  {/if}
</div>

<UnsavedGuard {unsaved} name={lastPart(picked ?? "")} onleave={() => (unsaved = false)} />

<style>
  .files {
    display: flex;
    flex-direction: column;
    gap: 8px;
    flex: 1;
    min-height: 0;
  }
  .files[hidden] {
    display: none;
  }
  .bar {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 0 0 0 8px;
    color: var(--color-text-muted);
  }
  .folder {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-weight: 600;
    color: var(--color-text-primary);
  }
  .tree {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    border-top: 1px solid color-mix(in srgb, var(--color-border) 55%, transparent);
    padding-top: 6px;
  }
  .copied {
    color: var(--color-accent);
  }
  .spinning :global(svg) {
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .spinning :global(svg) {
      animation: none;
    }
  }
</style>
