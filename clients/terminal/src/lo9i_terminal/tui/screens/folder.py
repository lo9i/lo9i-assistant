"""/folder: the folder panel's folder, as the web app shows it beside a conversation: the one it's handed to, with
what git says changed (listed at the top and marked in the tree, what was deleted struck through where it was), or
the home folder beside one that isn't. A file opens beside the tree: what changed in it when git lists it, its whole
text a key away, or its text otherwise. A file can be moved to the system's trash, once the user confirms, while
deleting is allowed (off until turned on, here or in the web app's Settings → General). Read again after each step the
agent reports and when it's done, and on Refresh: the handed folder's open folders and changes in one request, which
asks git once."""

from typing import ClassVar

from rich.console import Group, RenderableType
from rich.syntax import Syntax
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Checkbox, OptionList, Static, Tree
from textual.widgets.option_list import Option
from textual.widgets.tree import TreeNode

from lo9i.client.daemon_client import FoldersApi, ShownFolder
from lo9i.core.agent import (
    ClipboardError,
    FileChange,
    FolderChanges,
    FolderContents,
    FolderEntry,
    FolderRefresh,
    HandedFolderError,
    ListedFolder,
    Pasted,
)
from lo9i_terminal.folder_text import CHANGES, WHOLE_FILE, ChangeMarks, change_label, entry_label
from lo9i_terminal.i18n import t, translatable
from lo9i_terminal.tui.daemon_errors import reports_daemon_unavailable
from lo9i_terminal.tui.folder_tree import KeyedTree
from lo9i_terminal.tui.page import PageScreen
from lo9i_terminal.tui.screens.confirm import ConfirmScreen

_PICK = translatable("Pick a file to see it here.")
_NOT_TEXT = translatable("Can't be previewed: it isn't a text file.")
_DIFF_NOT_TEXT = translatable("Can't show what changed: it isn't a text file.")
_TRUNCATED = translatable("Too big to show whole: this is its start.")
_THEME = "ansi_dark"


class FolderScreen(PageScreen[None]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "dismiss", translatable("Close")),
        Binding("ctrl+r", "reload", translatable("Refresh")),
        Binding(".", "toggle_hidden", translatable("Hidden files")),
        Binding("ctrl+y", "copy_path", translatable("Copy full path")),
        # Where the terminal tells it from Ctrl+C (the kitty keyboard protocol); Ctrl+Y everywhere.
        Binding("ctrl+shift+c", "copy_path", show=False),
        Binding("super+shift+c", "copy_path", show=False),
    ]
    RELOADS_ON: ClassVar[frozenset[str]] = frozenset({"agent_task_progress", "agent_finished", "settings"})

    def __init__(self, folder: ShownFolder, folders: FoldersApi, title: str) -> None:
        super().__init__()
        self._folder = folder
        self._folders = folders
        self._title = title
        self._marks = ChangeMarks([])
        # The folders listed so far, by path, and the file shown with how ("diff" or "text").
        self._listed: set[str] = set()
        self._shown: str | None = None
        self._view = "text"
        self._deleting = False
        # Hidden files and folders (named with a dot) are left out until the user asks for them.
        self._hidden = False
        # The folder's full path as the daemon read it, which the entries' paths are relative to.
        self._root = ""

    def compose_page(self) -> ComposeResult:
        with Vertical(id="folder"):
            yield Static(self._title, id="folder-title", markup=False)
            with Horizontal(id="folder-main"):
                with Vertical(id="folder-side"):
                    if self._folder.has_changes:
                        yield Static(t("Changed"), id="folder-changed-title")
                        yield OptionList(id="folder-changes")
                    yield KeyedTree(self._title, id="folder-tree")
                with VerticalScroll(id="folder-view"):
                    yield Static(id="folder-file-title", markup=False)
                    yield Static(t(_PICK), id="folder-file")
            with Horizontal(id="folder-buttons"):
                yield Button(t(CHANGES), id="view-diff")
                yield Button(t(WHOLE_FILE), id="view-text")
                yield Button(t("Move to trash"), variant="error", id="trash")
                yield Checkbox(t("Show hidden files"), id="show-hidden")
                yield Checkbox(t("Allow deleting files"), id="allow-deleting")
                yield Button(t("Copy full path"), id="copy-path")
                yield Button(t("Refresh"), id="refresh")
                yield Button(t("Close"), id="close")

    @reports_daemon_unavailable
    async def on_mount(self) -> None:
        self.query_one("#folder-tree", Tree).root.expand()
        await self.reload()

    @reports_daemon_unavailable
    async def reload(self) -> None:
        """The folder, its changes, the open folders and the file shown, read again; and whether deleting is on."""
        tree = self.query_one("#folder-tree", Tree)
        opened = {n.data.path for n in _nodes(tree.root) if n.data is not None and n.is_expanded}
        found = await self._read_together(opened)
        self._show_changes(found.changes if found else None)
        self._listed.clear()
        await self._fill(tree.root, "", opened, {f.path: f for f in found.folders} if found else {})
        self._deleting = await self._folders.deleting()
        self.query_one("#allow-deleting", Checkbox).value = self._deleting
        if self._shown is not None:
            await self._show()
        self._update_buttons()

    async def action_reload(self) -> None:
        await self.reload()

    @on(Button.Pressed, "#copy-path")
    def action_copy_path(self) -> None:
        """Copies the full path of the entry under the tree's cursor, or of the folder itself."""
        if not self._root:
            return
        node = self.query_one("#folder-tree", Tree).cursor_node
        entry = node.data if node is not None else None
        copied = full_path(self._root, entry.path if isinstance(entry, FolderEntry) else "")
        self.app.copy_to_clipboard(copied)
        self.notify(t("Copied {path}", path=copied))

    @on(KeyedTree.CopyRequested)
    @reports_daemon_unavailable
    async def _copy_itself(self, event: KeyedTree.CopyRequested) -> None:
        """Puts the entry itself on the Mac's clipboard through the daemon, to paste in Finder."""
        try:
            await self._folder.copy_to_clipboard(event.path)
        except (ClipboardError, HandedFolderError) as e:
            self.notify(str(e), severity="error")
            return
        name = event.path.rsplit("/", 1)[-1] or self._title
        self.notify(t("Copied {name}: paste it in Finder to copy it there.", name=name))

    @on(KeyedTree.PasteRequested)
    @reports_daemon_unavailable
    async def _paste_here(self, event: KeyedTree.PasteRequested) -> None:
        """Copies the files on the Mac's clipboard into the folder under the cursor, or the one holding the file there,
        through the daemon; then shows them, the cursor on the first."""
        try:
            pasted = await self._folder.paste(event.path)
        except (ClipboardError, HandedFolderError) as e:
            self.notify(str(e), severity="error")
            return
        if not pasted.paths:
            self.notify(t("Nothing to paste: the clipboard holds no files."))
            return
        await self.reload()
        await self._show_pasted(pasted)
        many = len(pasted.paths) > 1
        name = pasted.paths[0].rsplit("/", 1)[-1]
        self.notify(t("Pasted {count} items.", count=len(pasted.paths)) if many else t("Pasted {name}.", name=name))

    async def _show_pasted(self, pasted: Pasted) -> None:
        """Opens the folder they went into and puts the cursor on the first one."""
        tree = self.query_one("#folder-tree", Tree)
        holder = next((n for n in _nodes(tree.root) if n.data is not None and n.data.path == pasted.folder), None)
        if holder is not None and not holder.is_expanded:
            await self._fill(holder, pasted.folder, set(), {})
            holder.expand()
        first = next((n for n in _nodes(tree.root) if n.data is not None and n.data.path == pasted.paths[0]), None)
        if first is not None:
            # Its line is known only once the tree has drawn the folder just opened.
            tree.call_after_refresh(tree.move_cursor, first)

    def action_toggle_hidden(self) -> None:
        self.query_one("#show-hidden", Checkbox).toggle()

    @on(Checkbox.Changed, "#show-hidden")
    async def _show_hidden(self, event: Checkbox.Changed) -> None:
        if event.value != self._hidden:
            self._hidden = event.value
            await self.reload()

    async def _read_together(self, opened: set[str]) -> FolderRefresh | None:
        """The handed folder's open folders and changes, read together; None for the home folder, which has no changes
        and whose folders are listed one at a time, or when it can't be read (said)."""
        if not self._folder.has_changes:
            return None
        try:
            return await self._folder.refresh(["", *sorted(opened)], self._hidden)
        except HandedFolderError as e:
            self.notify(str(e), severity="error")
            return None

    def _show_changes(self, found: FolderChanges | None) -> None:
        listed: list[FileChange] = found.changes if found else []
        self._marks = ChangeMarks(listed)
        if self._folder.has_changes:
            options = self.query_one("#folder-changes", OptionList)
            options.clear_options()
            options.add_options([Option(change_label(c), id=c.path) for c in listed])
            if found is not None and not found.repository:
                options.add_option(Option(t("Not a git repository: changes aren't tracked."), disabled=True))
            elif not listed:
                options.add_option(Option(t("Nothing changed."), disabled=True))

    async def _fill(
        self, node: TreeNode[FolderEntry | None], path: str, opened: set[str], read: dict[str, ListedFolder]
    ) -> None:
        """Lists `path` under `node`, then the folders in it that were open, open again: from `read` when there."""
        node.remove_children()
        self._listed.add(path)
        try:
            listing = await self._listing(path, read)
        except HandedFolderError as e:
            node.add_leaf(Text(str(e), style="red"))
            return
        if not path:
            self._root = listing.root
        for entry in listing.entries:
            label = entry_label(entry, self._marks.of(entry.path, entry.folder))
            if not entry.folder:
                node.add_leaf(label, data=entry)
                continue
            child = node.add(label, data=entry, allow_expand=True)
            if entry.path in opened:
                await self._fill(child, entry.path, opened, read)
                child.expand()
        if listing.truncated:
            node.add_leaf(t("More files than shown."))
        if not listing.entries:
            node.add_leaf(Text(t("Empty folder."), style="dim"))

    async def _listing(self, path: str, read: dict[str, ListedFolder]) -> FolderContents:
        """Raises HandedFolderError for a folder that can't be read."""
        if (listed := read.get(path)) is None:
            return await self._folder.contents(path, self._hidden)
        if listed.contents is None:
            raise HandedFolderError(listed.error)
        return listed.contents

    @on(Tree.NodeExpanded, "#folder-tree")
    @reports_daemon_unavailable
    async def _opened(self, event: Tree.NodeExpanded[FolderEntry | None]) -> None:
        entry = event.node.data
        if entry is not None and entry.folder and entry.path not in self._listed:
            await self._fill(event.node, entry.path, set(), {})

    @on(Tree.NodeSelected, "#folder-tree")
    @reports_daemon_unavailable
    async def _tree_picked(self, event: Tree.NodeSelected[FolderEntry | None]) -> None:
        entry = event.node.data
        if entry is not None and not entry.folder:
            await self._pick(entry.path)

    @on(OptionList.OptionSelected, "#folder-changes")
    @reports_daemon_unavailable
    async def _change_picked(self, event: OptionList.OptionSelected) -> None:
        path = event.option.id
        if path and not path.endswith("/"):
            await self._pick(path)

    async def _pick(self, path: str) -> None:
        self._shown = path
        self._view = "diff" if self._change() else "text"
        await self._show()

    def _change(self) -> str | None:
        if self._shown is None or not self._folder.has_changes:
            return None
        return self._marks.file_change(self._shown)

    async def _show(self) -> None:
        """The file shown, read again as it's shown: what changed in it, or its text."""
        path = self._shown
        if path is None:
            return
        self.query_one("#folder-file-title", Static).update(path)
        body: RenderableType
        try:
            body = await (self._diff(path) if self._view == "diff" else self._text(path))
        except HandedFolderError as e:
            body = Text(str(e), style="red")
        self.query_one("#folder-file", Static).update(body)
        self._update_buttons()

    async def _diff(self, path: str) -> RenderableType:
        found = await self._folder.diff(path)
        if found.text is None:
            return Text(t(_DIFF_NOT_TEXT), style="dim")
        return _with_note(Syntax(found.text, "diff", theme=_THEME), found.truncated)

    async def _text(self, path: str) -> RenderableType:
        found = await self._folder.file(path)
        if found.text is None:
            return Text(t(_NOT_TEXT), style="dim")
        lexer = Syntax.guess_lexer(path, found.text)
        return _with_note(Syntax(found.text, lexer, theme=_THEME), found.truncated)

    def _update_buttons(self) -> None:
        change = self._change()
        there = self._shown is not None and change != "deleted"
        for button, view in (("#view-diff", "diff"), ("#view-text", "text")):
            shown = self.query_one(button, Button)
            shown.display = change is not None and there
            shown.variant = "primary" if self._view == view else "default"
        self.query_one("#trash", Button).display = there and self._deleting

    @on(Button.Pressed, "#view-diff")
    @reports_daemon_unavailable
    async def _show_diff(self) -> None:
        self._view = "diff"
        await self._show()

    @on(Button.Pressed, "#view-text")
    @reports_daemon_unavailable
    async def _show_text(self) -> None:
        self._view = "text"
        await self._show()

    @on(Checkbox.Changed, "#allow-deleting")
    @reports_daemon_unavailable
    async def _allow_deleting(self, event: Checkbox.Changed) -> None:
        if event.value != self._deleting:
            self._deleting = await self._folders.set_deleting(event.value)
            self._update_buttons()

    @on(Button.Pressed, "#trash")
    @work
    @reports_daemon_unavailable
    async def _trash(self) -> None:
        path = self._shown
        question = t("Move {path} to the trash? You can take it back from there.", path=path)
        if path is None or not await self.app.push_screen_wait(ConfirmScreen(question, t("Move to trash"))):
            return
        try:
            await self._folder.delete(path)
        except HandedFolderError as e:
            self.notify(str(e), severity="error")
            return
        self._shown = None
        self.query_one("#folder-file-title", Static).update("")
        self.query_one("#folder-file", Static).update(t(_PICK))
        await self.reload()

    @on(Button.Pressed, "#refresh")
    async def _refresh(self) -> None:
        await self.reload()

    @on(Button.Pressed, "#close")
    def _close(self) -> None:
        self.dismiss()


def _nodes(node: TreeNode[FolderEntry | None]) -> list[TreeNode[FolderEntry | None]]:
    return [node, *(n for child in node.children for n in _nodes(child))]


def _with_note(body: Syntax, truncated: bool) -> RenderableType:
    return Group(Text(t(_TRUNCATED), style="dim"), body) if truncated else body


def full_path(root: str, path: str) -> str:
    """The full path of `path`, relative to the folder at `root` ("" for the folder itself)."""
    if not path:
        return root
    return f"{root}{path}" if root.endswith("/") else f"{root}/{path}"
