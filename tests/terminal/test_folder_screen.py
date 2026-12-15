"""/folder: the folder the conversation is handed to, with what changed there, or the home folder beside one that
isn't; a changed file opens on what changed, and a file goes to the trash once deleting is allowed."""

from rich.console import Group
from rich.syntax import Syntax
from textual.widgets import Button, Checkbox, OptionList, Static, Tree

from lo9i.core.agent import FileChange, FolderEntry, Handoff
from lo9i_terminal.folder_text import ChangeMarks, entry_label
from lo9i_terminal.tui.screens import ConfirmScreen, FolderScreen
from tests.terminal.conftest import wait_for


def test_the_tree_marks_changes_and_strikes_what_was_deleted():
    marks = ChangeMarks(
        [FileChange("src/app.py", "modified"), FileChange("old.py", "deleted"), FileChange("docs/", "untracked")]
    )
    assert (marks.of("src", True), marks.of("src/app.py", False), marks.of("docs/a.md", False)) == (
        "inside",
        "modified",
        "untracked",
    )
    assert marks.file_change("src") is None and marks.file_change("old.py") == "deleted"
    label = entry_label(FolderEntry("old.py", "old.py", False, 0, True), "deleted")
    assert label.plain == "old.py D" and "strike" in str(label.style)


async def _open(app, pilot):
    await pilot.click("#prompt")
    await pilot.press(*"/folder", "enter")
    await wait_for(pilot, lambda: isinstance(app.screen, FolderScreen))
    return app.screen


def _shown(screen) -> str:
    """The text the file's view shows: a Syntax's code, a note's words."""
    content = screen.query_one("#folder-file", Static).content
    if isinstance(content, Group):
        content = content.renderables[-1]
    return content.code if isinstance(content, Syntax) else str(content)


async def test_the_handed_folder_shows_what_changed_and_a_changed_file_opens_on_its_diff(app, client):
    client.conversations.handoffs["owner:abc"] = Handoff("claude-code", "claude", "Claude Code", "/repo")
    async with app.run_test(size=(160, 48)) as pilot:
        screen = await _open(app, pilot)
        changes = screen.query_one("#folder-changes", OptionList)
        await wait_for(pilot, lambda: changes.option_count == 2)
        tree = screen.query_one("#folder-tree", Tree)
        labels = [str(n.label) for n in tree.root.children]
        assert labels == ["src/ •", "README.md D", "notes.txt"]  # what was deleted, where it was
        changes.highlighted = 0
        changes.action_select()
        await wait_for(pilot, lambda: "+new" in _shown(screen))
        assert screen.query_one("#view-text", Button).display
        screen.query_one("#view-text", Button).press()
        await wait_for(pilot, lambda: "print('hi')" in _shown(screen))
        changes.highlighted = 1
        changes.action_select()  # a deleted file: what changed only, nothing to show whole
        await wait_for(pilot, lambda: "-old" in _shown(screen))
        assert not screen.query_one("#view-text", Button).display


async def test_a_refresh_reads_the_open_folders_and_changes_of_the_handed_folder_at_once(app, client):
    client.conversations.handoffs["owner:abc"] = Handoff("claude-code", "claude", "Claude Code", "/repo")
    folder = client.folders.handed_folder
    async with app.run_test(size=(160, 48)) as pilot:
        screen = await _open(app, pilot)
        tree = screen.query_one("#folder-tree", Tree)
        await wait_for(pilot, lambda: len(tree.root.children) == 3)
        tree.root.children[0].expand()  # src, listed when it's first opened
        await wait_for(pilot, lambda: folder.listed_alone == ["src"])
        await screen.reload()
        assert folder.refreshes == [[""], ["", "src"]] and folder.listed_alone == ["src"]
        assert [str(n.label) for n in tree.root.children[0].children] == ["app.py M"]


async def test_the_home_folder_has_no_changes_and_a_file_goes_to_the_trash_once_allowed(app, client):
    async with app.run_test(size=(160, 48)) as pilot:
        screen = await _open(app, pilot)
        assert not screen.query("#folder-changes")
        tree = screen.query_one("#folder-tree", Tree)
        await wait_for(pilot, lambda: [str(n.label) for n in tree.root.children] == ["todo.md"])
        tree.select_node(tree.root.children[0])
        await wait_for(pilot, lambda: "buy milk" in _shown(screen))
        trash = screen.query_one("#trash", Button)
        assert not trash.display  # deleting is off until turned on
        screen.query_one("#allow-deleting", Checkbox).value = True
        await wait_for(pilot, lambda: client.folders.deleting_on and trash.display)
        trash.press()
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("y")
        await wait_for(pilot, lambda: client.folders.home_folder.deleted == ["todo.md"])
        await wait_for(pilot, lambda: not tree.root.children or str(tree.root.children[0].label) != "todo.md")


async def test_hidden_files_show_only_once_asked_for(app, client):
    client.folders.home_folder.files[".bashrc"] = "alias ll='ls -l'\n"
    async with app.run_test(size=(160, 48)) as pilot:
        screen = await _open(app, pilot)
        tree = screen.query_one("#folder-tree", Tree)
        await wait_for(pilot, lambda: [str(n.label) for n in tree.root.children] == ["todo.md"])
        screen.query_one("#show-hidden", Checkbox).value = True
        await wait_for(pilot, lambda: [str(n.label) for n in tree.root.children] == [".bashrc", "todo.md"])
        screen.query_one("#show-hidden", Checkbox).value = False
        await wait_for(pilot, lambda: [str(n.label) for n in tree.root.children] == ["todo.md"])


async def test_copy_full_path_copies_the_entry_under_the_cursor_or_the_folder(app, client, monkeypatch):
    copied: list[str] = []
    monkeypatch.setattr(app, "copy_to_clipboard", copied.append)
    async with app.run_test(size=(160, 48)) as pilot:
        screen = await _open(app, pilot)
        tree = screen.query_one("#folder-tree", Tree)
        await wait_for(pilot, lambda: [str(n.label) for n in tree.root.children] == ["todo.md"])
        tree.move_cursor(tree.root)
        screen.action_copy_path()
        tree.move_cursor(tree.root.children[0])
        screen.action_copy_path()
        assert copied == ["/home/me", "/home/me/todo.md"]


async def test_the_tree_moves_by_keys_and_typed_letters_without_the_screens_letter_keys(app, client, monkeypatch):
    copied: list[str] = []
    monkeypatch.setattr(app, "copy_to_clipboard", copied.append)
    client.conversations.handoffs["owner:abc"] = Handoff("claude-code", "claude", "Claude Code", "/repo")
    async with app.run_test(size=(160, 48)) as pilot:
        screen = await _open(app, pilot)
        tree = screen.query_one("#folder-tree", Tree)
        await wait_for(pilot, lambda: len(tree.root.children) == 3)
        tree.focus()
        tree.move_cursor(tree.root)

        def at() -> str:
            node = tree.cursor_node
            return node.data.path if node is not None and node.data is not None else ""

        await pilot.press("n")
        assert at() == "notes.txt"
        await pilot.pause(1.1)  # what was typed is forgotten
        await pilot.press("s", "right")  # src, opened
        await wait_for(pilot, lambda: tree.root.children[0].is_expanded and bool(tree.root.children[0].children))
        await pilot.press("right")  # into it
        assert at() == "src/app.py"
        await pilot.press("left")  # to its parent
        assert at() == "src"
        await pilot.press("left")  # closed
        assert not tree.root.children[0].is_expanded
        await pilot.pause(1.1)
        await pilot.press("c")  # a letter typed, not Copy full path
        assert copied == []
        await pilot.press("ctrl+y")
        assert copied == ["/repo/src"]


async def test_ctrl_c_on_the_tree_copies_the_entry_itself_and_ctrl_y_its_path(app, client, monkeypatch):
    copied: list[str] = []
    monkeypatch.setattr(app, "copy_to_clipboard", copied.append)
    async with app.run_test(size=(160, 48)) as pilot:
        screen = await _open(app, pilot)
        tree = screen.query_one("#folder-tree", Tree)
        await wait_for(pilot, lambda: [str(n.label) for n in tree.root.children] == ["todo.md"])
        tree.focus()
        tree.move_cursor(tree.root.children[0])
        await pilot.press("ctrl+c")
        await wait_for(pilot, lambda: client.folders.home_folder.copied == ["todo.md"])
        assert app.is_running
        await pilot.press("ctrl+y")
        assert copied == ["/home/me/todo.md"]


async def test_ctrl_v_on_the_tree_pastes_the_clipboards_files_and_puts_the_cursor_on_them(app, client):
    client.conversations.handoffs["owner:abc"] = Handoff("claude-code", "claude", "Claude Code", "/repo")
    folder = client.folders.handed_folder
    async with app.run_test(size=(160, 48)) as pilot:
        screen = await _open(app, pilot)
        tree = screen.query_one("#folder-tree", Tree)
        await wait_for(pilot, lambda: len(tree.root.children) == 3)
        tree.focus()
        tree.move_cursor(tree.root.children[0])  # src, closed
        await pilot.press("ctrl+v")  # nothing on the clipboard
        await wait_for(pilot, lambda: folder.pasted_into == ["src"])
        folder.clipboard = ["copied.md"]
        await pilot.press("ctrl+v")
        await wait_for(pilot, lambda: _cursor_path(tree) == "src/copied.md")
        assert tree.root.children[0].is_expanded


def _cursor_path(tree: Tree) -> str:
    node = tree.cursor_node
    return node.data.path if node is not None and node.data is not None else ""
