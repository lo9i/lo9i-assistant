<script lang="ts">
  import { tick, untrack, type Snippet } from "svelte";
  import type { ShownFolder } from "$lib/api/client";
  import { ApiError } from "$lib/api/errors";
  import type { FileDiff, FilePreview, SavedFile } from "$lib/api/types";
  import type { FileView } from "$lib/chat/folderChanges";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { unsavedEdits } from "$lib/editor/unsavedEdits";
  import { t } from "$lib/i18n.svelte";
  import { describe } from "$lib/notices";
  import Confirm from "$lib/ui/Confirm.svelte";
  import FileText from "./FileText.svelte";

  // One file of a folder, read, edited and saved: in its tab beside the chat (ui/chat/FileTabs.svelte), or in the tree's
  // place in a plugin page's panel (HandedFolder.svelte). It opens on what git says changed in it, its text a click away,
  // or on its text when nothing did or edits were left in it. Whatever would lose edits not saved goes through `leave`,
  // which asks first. It can be deleted, to the system's trash, once the user confirms, while Settings → General allows
  // it (off until turned on).
  type Props = {
    /** The folder it's in, and the name its edits not saved are kept by. */
    shown: ShownFolder;
    folder: string;
    path: string;
    /** Not read while it's hidden; read again each time it shows. */
    hidden?: boolean;
    unsaved?: boolean;
    onback?: () => void;
    onsaved: () => void;
    ondeleted: () => void;
  };
  let { shown, folder, path, hidden = false, unsaved = $bindable(false), onback, onsaved, ondeleted }: Props = $props();
  const { notices } = useDaemon();
  const deletable = resource((c) => c.folders.deleting(), ["settings"]);
  const name = $derived(path.split("/").pop() ?? path);

  // Null until it's known whether it changed.
  let view = $state<FileView | null>(untrack(() => (unsavedEdits.of(folder, path) ? "text" : null)));
  let preview = $state<FilePreview | null>(null);
  let diff = $state<FileDiff | null>(null);
  let error = $state("");
  let reading = 0;
  let text = $state<FileText>();
  let deleting = $state(false);
  // What the user asked for that would lose the edits, until they answer.
  let leaving = $state.raw<(() => void) | null>(null);

  $effect(() => {
    if (!hidden) untrack(() => void refresh());
  });

  /** What changed in it, and its text when that's what shows, read again. */
  export async function refresh(): Promise<void> {
    const call = ++reading;
    try {
      const changed = await readDiff();
      if (call !== reading) return;
      diff = changed;
      if (!changed) view = "text";
      else if (view === null || (changed.status === "deleted" && !unsaved)) view = "diff";
      if (view === "text") {
        const found = await shown.file(path);
        if (call !== reading) return;
        preview = found;
      }
      error = "";
    } catch (e) {
      if (call !== reading) return;
      view ??= "text";
      error = describe(e);
    }
  }

  /** Null when git lists no change in it (404), or can't say while its text shows. */
  async function readDiff(): Promise<FileDiff | null> {
    if (!shown.hasChanges) return null;
    try {
      return await shown.diff(path);
    } catch (e) {
      if (view === "diff" && !(e instanceof ApiError && e.status === 404)) throw e;
      return null;
    }
  }

  /** Its size and buttons, for the strip of tabs. */
  export function actions(): Snippet | undefined {
    return text?.actions();
  }

  /** Goes on with `act`, asking first when it would lose edits. */
  export function leave(act: () => void): void {
    if (unsaved) leaving = act;
    else act();
  }

  function leaveAnswered(yes: boolean): void {
    const act = leaving;
    leaving = null;
    if (yes && act) void discard().then(act);
  }

  /** The editor hears of it before it goes away: as it's destroyed, Svelte gives it its props as they were last shown, so
   * dropped in the same change it would still see edits to keep (unsavedEdits). */
  async function discard(): Promise<void> {
    unsaved = false;
    await tick();
  }

  function show(to: FileView): void {
    if (to === view) return;
    leave(() => {
      view = to;
      error = "";
      void refresh();
    });
  }

  async function save(text: string, version: string): Promise<SavedFile> {
    try {
      return await shown.save(path, text, version);
    } finally {
      // One on its way may have read the file as it was before.
      reading++;
    }
  }

  function saved(file: FilePreview): void {
    preview = file;
    void refresh();
    onsaved();
  }

  async function remove(): Promise<void> {
    deleting = false;
    try {
      await shown.delete(path);
    } catch (e) {
      notices.report(e);
      return;
    }
    await discard();
    ondeleted();
  }
</script>

<FileText
  bind:this={text}
  {path}
  change={diff?.status ?? null}
  view={view ?? "text"}
  {preview}
  {diff}
  {error}
  bind:unsaved
  editing={{
    folder,
    onsave: save,
    onsaved: saved,
    onreload: () => void refresh(),
    onproblem: (e) => notices.report(e),
    onkept: () => notices.notify(t("editor.kept", { name }), "info"),
  }}
  onview={show}
  {onback}
  ondelete={deletable.data ? () => (deleting = true) : undefined}
/>

{#if deleting}
  <Confirm
    title={t("handedFolder.deleteTitle", { name })}
    text={t("handedFolder.deleteText", { path })}
    action={t("handedFolder.deleteAction")}
    onanswer={(yes) => (yes ? void remove() : (deleting = false))}
  />
{/if}
{#if leaving}
  <Confirm title={t("unsaved.title")} text={t("unsaved.text", { name })} action={t("unsaved.leave")} onanswer={leaveAnswered} />
{/if}
