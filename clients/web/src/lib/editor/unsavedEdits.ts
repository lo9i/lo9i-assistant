// Edits of the folder panel's files (ui/chat/folder/FileEditor.svelte) not saved when their editor went away without the
// user being asked: another conversation shown, one closed, the conversation handed to an agent. They're kept while the
// app stays open, by folder, and the panel opens on them again the next time it shows that folder. A reload asks first.

/** A file's text as it was being edited, and the version of the file it was read as. */
export type KeptEdit = { path: string; text: string; version: string };

class UnsavedEdits {
  readonly #kept = new Map<string, KeptEdit>();

  /** The edit kept in `folder`: of its file at `path`, or the last one of any. */
  of(folder: string, path?: string): KeptEdit | null {
    if (path !== undefined) return this.#kept.get(key(folder, path)) ?? null;
    const there = [...this.#kept].filter(([k]) => k.startsWith(key(folder, "")));
    return there.at(-1)?.[1] ?? null;
  }

  keep(folder: string, edit: KeptEdit): void {
    this.#kept.set(key(folder, edit.path), edit);
    addEventListener("beforeunload", asks);
  }

  drop(folder: string, path: string): void {
    this.#kept.delete(key(folder, path));
    if (!this.#kept.size) removeEventListener("beforeunload", asks);
  }

  /** A save that was on its way when its editor went ended: nothing is left to keep, but what was typed after it. */
  saved(folder: string, { path, text, version }: KeptEdit): void {
    const edit = this.of(folder, path);
    if (edit?.text === text) this.drop(folder, path);
    else if (edit) edit.version = version;
  }
}

const key = (folder: string, path: string) => `${folder}\n${path}`;
const asks = (event: Event) => event.preventDefault();

export const unsavedEdits = new UnsavedEdits();
