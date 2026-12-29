<script lang="ts">
  import Check from "@lucide/svelte/icons/check";
  import Copy from "@lucide/svelte/icons/copy";
  import Eye from "@lucide/svelte/icons/eye";
  import EyeOff from "@lucide/svelte/icons/eye-off";
  import FolderIcon from "@lucide/svelte/icons/folder";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import { tick, untrack } from "svelte";
  import { DaemonUnavailableError } from "$lib/api/errors";
  import type { FileDiff, FilePreview, FolderChanges, Handoff, Pasted, SavedFile } from "$lib/api/types";
  import { ChangeMarks, type ChangeKind, type FileView } from "$lib/chat/folderChanges";
  import { FolderTree, fullPath, type Listing } from "$lib/chat/folderTree.svelte";
  import { clipboardShortcut } from "$lib/chat/treeKeys";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { unsavedEdits } from "$lib/editor/unsavedEdits";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import Confirm from "$lib/ui/Confirm.svelte";
  import UnsavedGuard from "$lib/ui/UnsavedGuard.svelte";
  import ChangedFiles from "./ChangedFiles.svelte";
  import FileText from "./FileText.svelte";
  import KeyedTree from "./KeyedTree.svelte";

  // Beside a conversation handed to an agent (/claude): the folder it works in, as a tree opened a folder at a time
  // (what git says was deleted shown where it was), what git says changed there at the top, and a file when one is
  // picked: what changed in it when git lists it, its text otherwise. It follows the agent's work: each
  // step it reports and its end (`agent_task_progress`, `agent_finished`) list the folder and its changes again, at
  // most once every REFRESH_MS, so a burst of steps reads it once, in one request (ShownFolder.refresh) that asks git once. Beside any other conversation (no `handoff`): the
  // user's home folder, the same way but without changes, read again only when asked. A plugin's page
  // shows a folder of its own choosing (`folder`, ui/pages/FolderPanel.svelte), with its changes, read again when asked.
  // A file is edited in place and saved; going to another, back to the tree, to what changed in it or out of the page
  // asks first while it has edits not saved. A file shown can be deleted,
  // to the system's trash, once the user confirms, while Settings → General allows it (off until turned on).
  const REFRESH_MS = 1000;
  const COPIED_MS = 1500;

  // `picked` is the file shown, which the side panel holding this (RightPanel) gives more room; `hidden` while its other
  // tab shows, which keeps what's open here.
  type Props = {
    threadId: string;
    handoff: Handoff | null;
    /** A folder shown by its full path, whatever the conversation. */
    folder?: string;
    /** The file to open first. */
    open?: string | null;
    picked?: string | null;
    hidden?: boolean;
  };
  let { threadId, handoff, folder, open = null, picked = $bindable(null), hidden = false }: Props = $props();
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
  let copied = $state<string | null>(null);
  // The row the keyboard is on (KeyedTree.svelte), apart from the file opened; null until one is reached.
  let cursor = $state<string | null>(null);
  let keys = $state<KeyedTree>();
  let copiedTimer: ReturnType<typeof setTimeout> | undefined;
  const rootCopyLabel = $derived(copied === "" ? t("handedFolder.copiedPath") : t("handedFolder.copyFolderPath"));
  const deletable = resource((c) => c.folders.deleting(), ["settings"]);
  // What git says changed, read with the folders; the error, when reading them failed (not for a daemon away, which
  // the app says everywhere).
  let changes = $state<FolderChanges>();
  let changesError = $state<string | null>(null);
  const marks = $derived(new ChangeMarks((hasChanges && changes?.changes) || []));
  // What git says changed in the file picked: it opens on what changed, its text a click away.
  const pickedChange = $derived(picked === null ? null : fileChange(picked));
  let view = $state<FileView>("text");
  let preview = $state<FilePreview | null>(null);
  let diff = $state<FileDiff | null>(null);
  let previewError = $state("");
  let refreshing = $state(false);
  // The file the user asked to delete, until they confirm or cancel.
  let deleting = $state<string | null>(null);
  let reading = 0;
  // The file picked has edits not saved, and what the user asked for that would lose them, until they answer.
  let unsaved = $state(false);
  let leaving = $state.raw<(() => void) | null>(null);

  $effect(() => {
    void tree;
    untrack(() => void start());
  });

  /** The folder from its top, or on the file `open` names, or on the one with edits left here (unsavedEdits). */
  async function start(): Promise<void> {
    const [from, kept] = [tree, unsavedEdits.of(place, open ?? undefined)];
    [picked, cursor, leaving] = [null, null, null];
    if (kept) openFile(kept.path, "text");
    await refresh();
    // Once its changes are known, which say how it opens.
    if (open !== null && !kept && picked === null && tree === from) openFile(open);
  }

  /** Goes on with `act`, asking first when it would lose edits. */
  export function leave(act: () => void): void {
    if (unsaved) leaving = act;
    else act();
  }

  function leaveAnswered(yes: boolean): void {
    const act = leaving;
    leaving = null;
    if (!yes || !act) return;
    void discard().then(act);
  }

  /** The editor hears of it before it goes away: as it's destroyed, Svelte gives it its props as they were last shown, so
   * dropped in the same change it would still see edits to keep (unsavedEdits). */
  async function discard(): Promise<void> {
    unsaved = false;
    await tick();
  }

  $effect(() => {
    const thread = threadId;
    const handed = handoff !== null && folder === undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const soon = (data: Record<string, unknown>) => {
      if (data.thread_id !== thread || timer) return;
      timer = setTimeout(() => {
        timer = undefined;
        void refresh();
      }, REFRESH_MS);
    };
    const stop = handed ? hub.on(["agent_task_progress", "agent_finished"], soon) : () => {};
    const stopReconnect = hub.onReconnect(() => void refresh());
    return () => {
      stop();
      stopReconnect();
      clearTimeout(timer);
    };
  });

  /** The folder, its changes and the file shown, read again. */
  async function refresh(): Promise<void> {
    refreshing = true;
    await Promise.all([tree.refresh(hasChanges ? readTogether : undefined), picked ? read(picked) : Promise.resolve()]);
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

  function toggleHidden(): void {
    showHidden = !showHidden;
    void refresh();
  }

  function pick(path: string): void {
    leave(() => openFile(path));
  }

  function openFile(path: string, as: FileView = fileChange(path) ? "diff" : "text"): void {
    picked = path;
    view = as;
    [preview, diff, previewError] = [null, null, ""];
    void read(path);
  }

  function show(to: FileView): void {
    if (to === view) return;
    leave(() => {
      view = to;
      previewError = "";
      if (picked !== null) void read(picked);
    });
  }

  async function save(path: string, text: string, version: string): Promise<SavedFile> {
    try {
      return await shown.save(path, text, version);
    } finally {
      // One on its way may have read the file as it was before.
      reading++;
    }
  }

  function saved(file: FilePreview): void {
    preview = file;
    // What git says changed, its folder's size.
    void refresh();
  }

  /** The file picked, as it's shown: what changed in it, or its text. */
  async function read(path: string): Promise<void> {
    const call = ++reading;
    const from = shown;
    try {
      if (view === "diff") {
        const found = await from.diff(path);
        if (call === reading) [diff, previewError] = [found, ""];
      } else {
        const found = await from.file(path);
        if (call === reading) [preview, previewError] = [found, ""];
      }
    } catch (e) {
      if (call === reading) previewError = describe(e);
    }
  }

  function fileChange(path: string): ChangeKind | null {
    const mark = marks.of(path, false);
    return mark === null || mark === "inside" ? null : mark;
  }

  /** Deletes the file once the user confirms, then shows the tree without it. */
  async function remove(path: string): Promise<void> {
    deleting = null;
    try {
      await shown.delete(path);
    } catch (e) {
      notices.report(e);
      return;
    }
    if (picked === path) {
      await discard();
      picked = null;
    }
    void refresh();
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
      onclick={() => void refresh()}><RefreshCw size={14} /></button
    >
    <button class="btn btn--ghost btn--icon" title={hiddenLabel} aria-label={hiddenLabel} aria-pressed={showHidden} onclick={toggleHidden}
      >{#if showHidden}<EyeOff size={14} />{:else}<Eye size={14} />{/if}</button
    >
  </div>
  {#if picked !== null}
    {@const path = picked}
    {#key `${showing}\n${path}`}
      <FileText
        {path}
        change={pickedChange}
        {view}
        {preview}
        {diff}
        error={previewError}
        bind:unsaved
        editing={{
          folder: place,
          onsave: (text, version) => save(path, text, version),
          onsaved: saved,
          onreload: () => void read(path),
          onproblem: (e) => notices.report(e),
          onkept: (kept) => notices.notify(t("editor.kept", { name: lastPart(kept) }), "info"),
        }}
        onview={show}
        onback={backToTree}
        ondelete={deletable.data ? (path) => (deleting = path) : undefined}
      />
    {/key}
  {:else}
    {#if hasChanges}<ChangedFiles {changes} error={changesError} {picked} onpick={pick} />{/if}
    <div class="tree">
      <KeyedTree
        bind:this={keys}
        bind:cursor
        {tree}
        {marks}
        {picked}
        onpick={pick}
        oncopy={root ? (path) => void copyPath(path) : undefined}
        {copied}
        onkey={shortcut}
      />
    </div>
  {/if}
</div>

{#if deleting !== null}
  {@const path = deleting}
  <Confirm
    title={t("handedFolder.deleteTitle", { name: lastPart(path) })}
    text={t("handedFolder.deleteText", { path })}
    action={t("handedFolder.deleteAction")}
    onanswer={(yes) => (yes ? void remove(path) : (deleting = null))}
  />
{/if}

<UnsavedGuard {unsaved} name={lastPart(picked ?? "")} onleave={() => (unsaved = false)} />
{#if leaving}
  <Confirm
    title={t("unsaved.title")}
    text={t("unsaved.text", { name: lastPart(picked ?? "") })}
    action={t("unsaved.leave")}
    onanswer={leaveAnswered}
  />
{/if}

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
