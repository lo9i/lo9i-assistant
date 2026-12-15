<script lang="ts">
  import Check from "@lucide/svelte/icons/check";
  import Copy from "@lucide/svelte/icons/copy";
  import Eye from "@lucide/svelte/icons/eye";
  import EyeOff from "@lucide/svelte/icons/eye-off";
  import FolderIcon from "@lucide/svelte/icons/folder";
  import PanelRightClose from "@lucide/svelte/icons/panel-right-close";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import { tick, untrack } from "svelte";
  import { DaemonUnavailableError } from "$lib/api/errors";
  import type { FileDiff, FilePreview, FolderChanges, Handoff, Pasted } from "$lib/api/types";
  import { ChangeMarks, type ChangeKind, type FileView } from "$lib/chat/folderChanges";
  import { FolderTree, fullPath, type Listing } from "$lib/chat/folderTree.svelte";
  import { TypeAhead, arrowMove, clipboardShortcut, shownEntries, typedKey, type TreeMove } from "$lib/chat/treeKeys";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import { panelWidth, panelWidths } from "$lib/panelWidths.svelte";
  import Confirm from "$lib/ui/Confirm.svelte";
  import ChangedFiles from "./ChangedFiles.svelte";
  import FileText from "./FileText.svelte";
  import FolderLevel from "./FolderLevel.svelte";
  import PanelDivider from "../PanelDivider.svelte";

  // Beside a conversation handed to an agent (/claude): the folder it works in, as a tree opened a folder at a time
  // (what git says was deleted shown where it was), what git says changed there at the top, and a file when one is
  // picked: what changed in it when git lists it, its text otherwise. It follows the agent's work: each
  // step it reports and its end (`agent_task_progress`, `agent_finished`) list the folder and its changes again, at
  // most once every REFRESH_MS, so a burst of steps reads it once, in one request (agentRefresh) that asks git once. Beside any other conversation (no `handoff`): the
  // user's home folder, the same way but without changes, read again only when asked. A file shown can be deleted,
  // to the system's trash, once the user confirms, while Settings → General allows it (off until turned on).
  const REFRESH_MS = 1000;
  const COPIED_MS = 1500;
  const MOVE_KEYS = new Set(["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "Enter"]);

  type Props = { threadId: string; handoff: Handoff | null; onclose: () => void };
  let { threadId, handoff, onclose }: Props = $props();
  const { client, hub, notices } = useDaemon();

  // Hidden files and folders (named with a dot) are left out until the user asks for them; read when each folder is
  // listed, so switching lists the tree again rather than making a new one.
  let showHidden = $state(false);
  const hiddenLabel = $derived(showHidden ? t("handedFolder.hideHidden") : t("handedFolder.showHidden"));

  // A new tree for another conversation or folder.
  const tree = $derived.by(() => {
    const thread = threadId;
    if (handoff === null) return new FolderTree((path) => client.folders.home(path, showHidden));
    void handoff.folder;
    return new FolderTree((path) => client.conversations.agentFolder(thread, path, showHidden));
  });
  // The folder's full path as the daemon read it (links followed), which every entry's path is relative to; the path
  // copied last, marked done for a moment.
  const root = $derived.by(() => {
    const top = tree.listings[""];
    return top && "contents" in top ? top.contents.root : "";
  });
  let copied = $state<string | null>(null);
  // The row the keyboard is on (lib/chat/treeKeys.ts), apart from the file opened; null until one is reached.
  let cursor = $state<string | null>(null);
  let treeElement = $state<HTMLElement>();
  const typeAhead = new TypeAhead();
  let copiedTimer: ReturnType<typeof setTimeout> | undefined;
  const rootCopyLabel = $derived(copied === "" ? t("handedFolder.copiedPath") : t("handedFolder.copyFolderPath"));
  const deletable = resource((c) => c.folders.deleting(), ["settings"]);
  // What git says changed, read with the folders; the error, when reading them failed (not for a daemon away, which
  // the app says everywhere).
  let changes = $state<FolderChanges>();
  let changesError = $state<string | null>(null);
  const marks = $derived(new ChangeMarks((handoff && changes?.changes) || []));
  const hideLabel = $derived(handoff ? t("handedFolder.hide") : t("handedFolder.hideHome"));
  let picked = $state<string | null>(null);
  // What git says changed in the file picked: it opens on what changed, its text a click away.
  const pickedChange = $derived(picked === null ? null : fileChange(picked));
  let view = $state<FileView>("text");
  let preview = $state<FilePreview | null>(null);
  let diff = $state<FileDiff | null>(null);
  let previewError = $state("");
  // The divider before it drags it wider or narrower: the tree and a file open each keep their own width.
  const widthName = $derived(picked === null ? "folder" : "folder.file");
  const width = $derived(panelWidth(widthName));
  let refreshing = $state(false);
  // The file the user asked to delete, until they confirm or cancel.
  let deleting = $state<string | null>(null);
  let reading = 0;

  $effect(() => {
    void tree;
    untrack(() => {
      picked = null;
      cursor = null;
      void refresh();
    });
  });

  $effect(() => {
    const thread = threadId;
    const handed = handoff !== null;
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
    await Promise.all([tree.refresh(handoff ? readHanded : undefined), picked ? read(picked) : Promise.resolve()]);
    refreshing = false;
  }

  /** The handed folder's open folders and its changes, together. */
  async function readHanded(paths: string[]): Promise<Record<string, Listing>> {
    try {
      const found = await client.conversations.agentRefresh(threadId, paths, showHidden);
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

  /** Arrow keys, Home, End and Enter move through the tree; letters typed jump to a name starting with them. */
  function keyed(event: KeyboardEvent): void {
    if (!(event.target instanceof HTMLElement) || !event.target.closest("[data-path]")) return;
    const entries = shownEntries(tree.listings, tree.opened);
    const shortcut = clipboardShortcut(event);
    if (shortcut) {
      event.preventDefault();
      if (shortcut === "paste") void pasteInto(cursor ?? "");
      else if (cursor !== null) void (shortcut === "copyPath" ? copyPath(cursor) : copyFile(cursor));
    } else if (typedKey(event)) {
      event.preventDefault();
      const found = typeAhead.next(event.key, entries, cursor);
      if (found !== null) void focusRow(found);
    } else if (MOVE_KEYS.has(event.key)) {
      // Taken even when it moves nothing, so Enter doesn't also press the row.
      event.preventDefault();
      const move = arrowMove(event.key, entries, cursor, tree.opened);
      if (move) void apply(move);
    }
  }

  async function apply(move: TreeMove): Promise<void> {
    if (move.kind === "file") return pick(move.path);
    if (move.kind === "cursor") return focusRow(move.path);
    if (!!tree.opened[move.path] !== (move.kind === "open")) await tree.toggle(move.path);
  }

  /** Puts the cursor on `path`, its row focused and scrolled into view. */
  async function focusRow(path: string | null): Promise<void> {
    cursor = path;
    await tick();
    if (path === null || !treeElement) return;
    const row = [...treeElement.querySelectorAll<HTMLElement>("[data-path]")].find((r) => r.dataset.path === path);
    row?.focus({ preventScroll: true });
    row?.scrollIntoView({ block: "nearest" });
  }

  /** A row clicked or tabbed to takes the cursor. */
  function reached(event: Event): void {
    const row = event.target instanceof HTMLElement ? event.target.closest<HTMLElement>("[data-path]") : null;
    if (row?.dataset.path !== undefined) cursor = row.dataset.path;
  }

  /** Back from a file to the tree, the keyboard where it was. */
  function backToTree(): void {
    picked = null;
    void focusRow(cursor);
  }

  /** Puts the file or folder itself on the Mac's clipboard, as Finder's Copy does, to paste in Finder. */
  async function copyFile(path: string): Promise<void> {
    try {
      await (handoff ? client.conversations.copyAgentFile(threadId, path) : client.folders.copyHomeFile(path));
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
      pasted = await (handoff ? client.conversations.pasteIntoAgentFolder(threadId, path) : client.folders.pasteIntoHome(path));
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
    picked = path;
    view = fileChange(path) ? "diff" : "text";
    [preview, diff, previewError] = [null, null, ""];
    void read(path);
  }

  function show(shown: FileView): void {
    view = shown;
    previewError = "";
    if (picked !== null) void read(picked);
  }

  /** The file picked, as it's shown: what changed in it, or its text. */
  async function read(path: string): Promise<void> {
    const call = ++reading;
    const shown = view;
    try {
      if (shown === "diff") {
        const found = await client.conversations.agentDiff(threadId, path);
        if (call === reading) [diff, previewError] = [found, ""];
      } else {
        const found = handoff ? await client.conversations.agentFile(threadId, path) : await client.folders.homeFile(path);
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
      await (handoff ? client.conversations.deleteAgentFile(threadId, path) : client.folders.deleteHomeFile(path));
    } catch (e) {
      notices.report(e);
      return;
    }
    if (picked === path) picked = null;
    void refresh();
  }

  function lastPart(path: string): string {
    return path.split("/").filter(Boolean).pop() ?? path;
  }
</script>

<PanelDivider name={widthName} />
<aside
  class="panel surface--glass"
  class:previewing={picked !== null}
  class:sized={width !== undefined}
  class:resizing={panelWidths.dragging === widthName}
  style:--chosen-width={width}
  aria-label={t("handedFolder.title")}
>
  <header>
    <FolderIcon size={14} />
    {#if handoff}
      <span class="folder" title={handoff.folder}>{lastPart(handoff.folder)}</span>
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
    <button class="btn btn--ghost btn--icon" title={hideLabel} aria-label={hideLabel} onclick={onclose}
      ><PanelRightClose size={14} /></button
    >
  </header>
  {#if picked !== null}
    <FileText
      path={picked}
      change={pickedChange}
      {view}
      {preview}
      {diff}
      error={previewError}
      onview={show}
      onback={backToTree}
      ondelete={deletable.data ? (path) => (deleting = path) : undefined}
    />
  {:else}
    {#if handoff}<ChangedFiles {changes} error={changesError} {picked} onpick={pick} />{/if}
    <!-- svelte-ignore a11y_no_static_element_interactions: the keys reach it from the tree's focused row -->
    <div class="tree" bind:this={treeElement} onkeydown={keyed} onfocusin={reached} onclick={reached}>
      <FolderLevel
        path=""
        listings={tree.listings}
        opened={tree.opened}
        {marks}
        {picked}
        ontoggle={(path) => void tree.toggle(path)}
        onpick={pick}
        oncopy={root ? (path) => void copyPath(path) : undefined}
        {copied}
        {cursor}
      />
    </div>
  {/if}
</aside>

{#if deleting !== null}
  {@const path = deleting}
  <Confirm
    title={t("handedFolder.deleteTitle", { name: lastPart(path) })}
    text={t("handedFolder.deleteText", { path })}
    action={t("handedFolder.deleteAction")}
    onanswer={(yes) => (yes ? void remove(path) : (deleting = null))}
  />
{/if}

<style>
  .panel {
    display: flex;
    flex-direction: column;
    gap: 8px;
    /* Beside the chat and the other panels: when there isn't room for all, each gives way in proportion to its width
     (the chat keeping its least, ChatPanel), and what it holds stays inside it rather than running under the next. */
    width: 300px;
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    min-height: 0;
    height: 100%;
    padding: 10px 8px;
    transition: width 0.15s ease;
  }
  /* A file's text needs more room than its name. */
  .panel.previewing {
    width: min(50%, 720px);
  }
  /* Dragged to a width of its own: that one, the chat keeping some room whatever the window. */
  .panel.sized {
    width: var(--chosen-width);
    max-width: calc(100% - 320px);
  }
  .panel.resizing {
    transition: none;
  }
  header {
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
  /* Narrow, it covers the chat from the right instead of taking room beside it. */
  @media (max-width: 900px) {
    .panel,
    .panel.previewing,
    .panel.sized {
      position: absolute;
      top: 0;
      right: 0;
      bottom: 0;
      z-index: var(--z-popover);
      width: min(100%, 420px);
      background: var(--surface-modal-bg);
      box-shadow: var(--shadow-popover);
    }
  }
</style>
