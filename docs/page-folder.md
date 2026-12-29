# A folder shown from a page

A plugin's web page can show one of the user's folders in lo9i's own folder panel, the one beside a conversation: its
tree, what git says changed there, and a file in the code editor, saved from there. A page needs no tree, editor or file
routes of its own.

```js
window.parent.postMessage({ type: "lo9i:open-folder", folder: "/Users/me/projects/app" }, "*");
```

- `folder`: its full path, or from `~`.
- `path`: a file in it to open at once, relative to it (`src/app.py`). Optional.

The web app opens the panel over the page's right side, above the Ask card, with × (or Esc) to close it. Nothing comes back
to the page. Asked for another folder while one is open, it shows that one instead, asking the user first about edits
not saved. Outside lo9i (`window.parent === window`) nothing hears the message: say so in the page. The projects plugin's
Files button is the example.

Only this Mac's folders can be shown, not another computer's: the hosts plugin opens the files of its This Mac side here,
and only copies a host's.

## What it can show

The panel is the app's (`clients/web/src/lib/ui/pages/FolderPanel.svelte`, around `ui/chat/folder/HandedFolder.svelte`), on
another origin than the page. The page's scripts can open it, but can't read a file in it, write one or press anything.

The daemon reads and saves in it under `/folders/at?folder=…` with the rules of every folder the panel shows
(`core/handed_folder/`):

- The folder has to be the user's own (its owner on disk is the user lo9i runs as): `/` or `/etc` is refused.
- Only what's inside it is reached, never through `..` or a link leading out.
- `.git`, `node_modules`, `.venv` and what git ignores (a `.env`) are never shown, read or saved.
- Deleting a file needs it turned on in Settings → General, as anywhere.

## Editing

A file up to 1 MB of text opens in the editor (CodeMirror, `lib/editor/codeEditor.ts`); a bigger one shows its start, only
to read. Save, or Ctrl/Cmd+S, sends it with the version it was read as (`PUT …/file`, `core/handed_folder/saving.py`): if
the file changed on disk since, the daemon answers 409 and saves nothing, and the editor keeps the edits until the user
discards them. Going to another file, closing the panel or leaving the page asks first while there are edits not saved.
