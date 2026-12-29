<script lang="ts">
  import { onDestroy, untrack } from "svelte";
  import { ApiError } from "$lib/api/errors";
  import type { FilePreview, SavedFile } from "$lib/api/types";
  import type { CodeEditor } from "$lib/editor/codeEditor";
  import { unsavedEdits } from "$lib/editor/unsavedEdits";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import { theme } from "$lib/theme.svelte";

  // A file of the folder panel in the app's code editor (lib/editor/codeEditor.ts), saved with Ctrl/Cmd+S or the panel's
  // Save. The daemon refuses to save over a file that changed since it was read (core/handed_folder/saving.py): then, or
  // when a refresh finds it changed under edits not saved, a note says so and the edits stay until the user reloads it.
  // Without edits, the file read again just takes its place. One that isn't whole here (`preview.version` empty) is only
  // read. Taken away with edits the user wasn't asked about, it leaves them in unsavedEdits, under `folder`.
  type Props = {
    folder: string;
    preview: FilePreview;
    /** Why it couldn't be read again, its edits still here. */
    error: string;
    unsaved: boolean;
    saving: boolean;
    onsave: (text: string, version: string) => Promise<SavedFile>;
    /** Saved: the file as it is now. */
    onsaved: (file: FilePreview) => void;
    onreload: () => void;
    onproblem: (error: unknown) => void;
    onkept: (path: string) => void;
  };
  let {
    folder,
    preview,
    error,
    unsaved = $bindable(),
    saving = $bindable(),
    onsave,
    onsaved,
    onreload,
    onproblem,
    onkept,
  }: Props = $props();

  let element = $state<HTMLElement>();
  let editor: CodeEditor | null = null;
  let failed = $state("");
  // The file changed on disk under the edits here.
  let changed = $state(false);
  // What the editor was last given.
  let shown: FilePreview | null = null;
  // This component is one file's (FileText.svelte), whatever its props say as it goes away.
  const at = untrack(() => ({ folder, path: preview.path }));
  let gone = false;

  $effect(() => {
    const [found, parent] = [preview, element];
    if (parent) untrack(() => void show(found, parent));
  });
  $effect(() => {
    const dark = theme.resolved === "dark";
    untrack(() => editor?.setDark(dark));
  });
  onDestroy(() => {
    gone = true;
    if (unsaved && editor && shown) {
      unsavedEdits.keep(at.folder, { path: at.path, text: editor.toSave().text, version: shown.version });
      onkept(at.path);
    }
    unsaved = saving = false;
    editor?.destroy();
  });

  async function show(found: FilePreview, parent: HTMLElement): Promise<void> {
    let made: typeof import("$lib/editor/codeEditor");
    try {
      made = await import("$lib/editor/codeEditor");
    } catch (e) {
      failed = describe(e);
      return;
    }
    if (gone || found !== preview || found.text === null) return;
    if (shown && found.version === shown.version && found.text === shown.text) return;
    if (unsaved) {
      if (!saving) changed = true;
      return;
    }
    const [place, focused] = [editor?.place(), editor?.focused() ?? !shown];
    editor?.destroy();
    shown = found;
    editor = made.createEditor({
      parent,
      name: at.path.split("/").pop() ?? at.path,
      text: found.text,
      label: at.path,
      dark: theme.resolved === "dark",
      readOnly: !found.version,
      at: place,
      phrases: phrases(),
      onchange: (is) => (unsaved = is),
      onsave: () => void save(),
    });
    takeKept(found);
    if (focused) editor.focus();
  }

  /** The edits left here before, in the editor again. */
  function takeKept(found: FilePreview): void {
    const kept = unsavedEdits.of(at.folder, at.path);
    if (!kept || !found.version) return;
    unsavedEdits.drop(at.folder, at.path);
    editor?.edit(kept.text);
    if (kept.version === found.version || !unsaved) return;
    // Saving still goes by the version the edits were made on, which the daemon refuses.
    shown = { ...found, version: kept.version };
    changed = true;
  }

  export async function save(): Promise<void> {
    if (saving || !unsaved || !editor || !shown) return;
    const { text, done } = editor.toSave();
    saving = true;
    try {
      const saved = await onsave(text, shown.version);
      if (gone) return unsavedEdits.saved(at.folder, { path: at.path, text, version: saved.version });
      shown = { ...shown, ...saved, text };
      changed = false;
      done();
      onsaved(shown);
    } catch (e) {
      if (!gone && e instanceof ApiError && e.status === 409) changed = true;
      else onproblem(e);
    } finally {
      if (!gone) saving = false;
    }
  }

  export function find(): void {
    editor?.find();
  }

  function reload(): void {
    unsaved = changed = false;
    // Whatever it's read as now is shown, the same file included.
    shown = null;
    onreload();
  }

  /** CodeMirror's words for its search, by its own names for them. */
  function phrases(): Record<string, string> {
    return {
      Find: t("editor.find"),
      Replace: t("editor.replaceWith"),
      next: t("editor.next"),
      previous: t("editor.previous"),
      all: t("editor.all"),
      "match case": t("editor.matchCase"),
      regexp: t("editor.regexp"),
      "by word": t("editor.byWord"),
      replace: t("editor.replace"),
      "replace all": t("editor.replaceAll"),
      close: t("common.close"),
      "Go to line": t("editor.goToLine"),
      go: t("editor.go"),
      "current match": t("editor.currentMatch"),
      "on line": t("editor.onLine"),
      "replaced match on line $": t("editor.replacedOnLine"),
      "replaced $ matches": t("editor.replacedMatches"),
    };
  }
</script>

{#if changed}
  <div class="changed" role="alert">
    <span>{t("editor.changedOnDisk")}</span>
    <button class="btn btn--neutral btn--sm" onclick={reload}>{t("editor.reload")}</button>
  </div>
{/if}
{#if error || failed}<p class="note error-text">{error || failed}</p>{/if}
<div class="code" bind:this={element}></div>

<style>
  .code {
    flex: 1;
    min-height: 0;
    overflow: hidden;
    /* CodeMirror puts its find bar at z-index 300, over the app's dialogs. */
    isolation: isolate;
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--color-text-primary) 4%, transparent);
  }
  .changed {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px 12px;
    margin-bottom: 6px;
    padding: 6px 8px;
    border-radius: var(--radius-sm);
    background: color-mix(in srgb, var(--color-warn) 12%, transparent);
    font-size: var(--font-size-xs);
  }
  .note {
    margin: 0;
    padding: 4px 8px;
  }
</style>
