<script lang="ts">
  import ArrowLeft from "@lucide/svelte/icons/arrow-left";
  import Search from "@lucide/svelte/icons/search";
  import Trash2 from "@lucide/svelte/icons/trash-2";
  import type { ComponentProps, Snippet } from "svelte";
  import type { FileDiff, FilePreview } from "$lib/api/types";
  import { diffLines, type ChangeKind, type FileView } from "$lib/chat/folderChanges";
  import { t } from "$lib/i18n.svelte";
  import { fileSize } from "$lib/logs";
  import FileEditor from "./FileEditor.svelte";

  // A file of the folder, as the daemon sent it (never served as a page, so nothing in it runs):
  // for a file git says changed, what changed (`git diff`), its lines coloured, with its whole text a click away while
  // it's still there; for any other, its text in the editor (FileEditor.svelte), only the start for a big one, not to be
  // edited then, or a line saying it isn't text. While it has edits not saved (`unsaved`), they stay in the editor
  // whatever reading it again says. Once it's read, a file still there can be deleted (`ondelete`, which asks first) when deleting is allowed.
  type Props = {
    path: string;
    // What git says changed in it; null for a file it doesn't list (or the home folder's).
    change: ChangeKind | null;
    view: FileView;
    preview: FilePreview | null;
    diff: FileDiff | null;
    error: string;
    unsaved?: boolean;
    /** What the editor needs of the folder's panel. */
    editing: Pick<ComponentProps<typeof FileEditor>, "folder" | "onsave" | "onsaved" | "onreload" | "onproblem" | "onkept">;
    onview: (view: FileView) => void;
    /** Back to the tree, where the file shows in its place: only there does it have its path and buttons above it. */
    onback?: () => void;
    ondelete?: (path: string) => void;
  };
  let { path, change, view, preview, diff, error, unsaved = $bindable(false), editing, onview, onback, ondelete }: Props = $props();
  const read = $derived(view === "diff" ? diff : preview);
  const there = $derived(change !== "deleted");
  let editor = $state<FileEditor>();
  let saving = $state(false);

  /** Its size and buttons, for the strip of tabs to show while its tab does (ui/chat/DetailTabs.svelte). */
  export function actions(): Snippet {
    return buttons;
  }
</script>

{#snippet buttons()}
  {#if preview && view === "text"}<span class="text-caption">{fileSize(preview.size)}</span>{/if}
  {#if editor && preview && view === "text"}
    <button class="btn btn--ghost btn--icon" title={t("editor.find")} aria-label={t("editor.find")} onclick={() => editor?.find()}
      ><Search size={14} /></button
    >
    {#if preview.version}
      <!-- Pressed, it leaves the focus in the editor: it's disabled once saved, and what's typed next would go nowhere. -->
      <button
        class="btn btn--primary btn--sm"
        disabled={!unsaved || saving}
        onmousedown={(e) => e.preventDefault()}
        onclick={() => void editor?.save()}>{t("common.save")}</button
      >
    {/if}
  {/if}
  {#if read && there && ondelete}
    <button
      class="btn btn--ghost btn--icon delete"
      title={t("handedFolder.delete")}
      aria-label={t("handedFolder.delete")}
      onclick={() => ondelete?.(path)}><Trash2 size={14} /></button
    >
  {/if}
{/snippet}

<section class="file" aria-label={path}>
  {#if onback}
    <header>
      <button class="btn btn--ghost btn--icon" title={t("handedFolder.back")} aria-label={t("handedFolder.back")} onclick={onback}
        ><ArrowLeft size={14} /></button
      >
      <span class="path" title={path}>{path}</span>
      {@render buttons()}
    </header>
  {/if}
  {#if change && there}
    <div class="views" role="group" aria-label={t("handedFolder.view")}>
      <button
        class="btn btn--sm"
        class:btn--neutral={view === "diff"}
        class:btn--ghost={view !== "diff"}
        aria-pressed={view === "diff"}
        onclick={() => onview("diff")}>{t("handedFolder.changes")}</button
      >
      <button
        class="btn btn--sm"
        class:btn--neutral={view === "text"}
        class:btn--ghost={view !== "text"}
        aria-pressed={view === "text"}
        onclick={() => onview("text")}>{t("handedFolder.wholeFile")}</button
      >
    </div>
  {/if}
  {#if error && !unsaved}
    <p class="note error-text">{error}</p>
  {:else if !read}
    <p class="note text-caption">{t("common.loading")}</p>
  {:else if read.text === null}
    <p class="note text-meta">{t(view === "diff" ? "handedFolder.diffNotText" : "handedFolder.notPreviewable")}</p>
  {:else if view === "diff"}
    {#if read.truncated}<p class="note text-caption">{t("handedFolder.diffTruncated")}</p>{/if}
    <pre class="diff">{#each diffLines(read.text) as line, i (i)}<span class="line line--{line.kind}">{line.text || " "}</span>{/each}</pre>
  {:else if preview}
    {#if preview.truncated}<p class="note text-caption">{t("handedFolder.truncated", { size: fileSize(preview.size) })}</p>{/if}
    <FileEditor bind:this={editor} bind:unsaved bind:saving {preview} {error} {...editing} />
  {/if}
</section>

<style>
  .file {
    display: flex;
    flex-direction: column;
    min-height: 0;
    flex: 1;
  }
  header {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 0 4px 6px;
  }
  .path {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-weight: 600;
  }
  .views {
    display: flex;
    gap: 4px;
    padding: 0 4px 6px;
  }
  pre {
    flex: 1;
    min-height: 0;
    margin: 0;
    padding: 10px 12px;
    overflow: auto;
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--color-text-primary) 4%, transparent);
    font-family: var(--font-mono);
    font-size: var(--font-size-xs);
    line-height: 1.5;
    tab-size: 4;
  }
  /* A line each, wide as the longest, so a line's colour runs the whole width when it scrolls sideways. */
  .diff {
    display: grid;
    align-content: start;
    padding: 6px 0;
  }
  .line {
    padding: 0 12px;
    white-space: pre;
  }
  .line--added {
    background: color-mix(in srgb, var(--color-success) 14%, transparent);
  }
  .line--removed {
    background: color-mix(in srgb, var(--color-danger) 14%, transparent);
  }
  .line--hunk {
    color: var(--color-accent);
  }
  .line--meta {
    color: var(--color-text-faint);
  }
  .note {
    margin: 0;
    padding: 4px 8px;
  }
  .delete:hover {
    color: var(--color-danger);
  }
</style>
