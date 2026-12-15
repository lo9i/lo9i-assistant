"""The folder screen's tree moved through from the keyboard as Finder's is: Textual's Tree moves up and down and opens
with Enter; this adds Right (opens a folder, or goes into an open one), Left (closes an open folder, or goes to its
parent) and typing a name's first letters, which goes to the first entry shown starting with them, the same letter
typed again to the next one."""

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import ClassVar

from textual import events
from textual.binding import Binding, BindingType
from textual.message import Message
from textual.widgets import Tree
from textual.widgets.tree import TreeNode

from lo9i.core.agent import FolderEntry

# What typing builds up is forgotten after this long without a key.
TYPED_RESET_SECONDS = 1.0


class TypeAhead:
    """The letters typed so far, building up while they come within TYPED_RESET_SECONDS of each other."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._typed = ""
        self._last = float("-inf")

    def next(self, key: str, names: list[str], at: int) -> int | None:
        """The index of the name `key` moves to, from the one at `at` (-1 for none); None when none matches."""
        now = self._clock()
        if now - self._last > TYPED_RESET_SECONDS:
            self._typed = ""
        self._last = now
        self._typed += key.lower()
        lowered = [name.lower() for name in names]
        if len(self._typed) > 1 and len(set(self._typed)) == 1:
            return _cycled(lowered, self._typed[0], at)
        return next((i for i, name in enumerate(lowered) if name.startswith(self._typed)), None)


def _cycled(names: list[str], letter: str, at: int) -> int | None:
    """The next name after `at` starting with `letter`, from the top again after the last."""
    for step in range(1, len(names) + 1):
        index = (at + step) % len(names)
        if names[index].startswith(letter):
            return index
    return None


class KeyedTree(Tree[FolderEntry | None]):
    """Ctrl+C (CopiesItself) asks the screen to copy the entry under the cursor itself, to paste in Finder, and Ctrl+V
    to paste the clipboard's files into it, or into the folder holding it (the app's own Ctrl+V works only in the
    message box); Cmd+C and Cmd+V too, where
    the terminal tells the app about Cmd (the kitty keyboard protocol, with Cmd not kept for the terminal's own)."""

    @dataclass
    class CopyRequested(Message):
        # Relative to the folder shown; "" for the folder itself.
        path: str

    @dataclass
    class PasteRequested(Message):
        # Relative to the folder shown; "" for the folder itself.
        path: str

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("right", "into_folder", show=False),
        Binding("left", "out_of_folder", show=False),
        Binding("super+c", "copy_itself", show=False),
        Binding("ctrl+v", "paste_itself", show=False),
        Binding("super+v", "paste_itself", show=False),
    ]

    def __init__(self, label: str, *, id: str | None = None) -> None:
        super().__init__(label, data=None, id=id)
        self._type_ahead = TypeAhead()

    def copy_itself(self) -> bool:
        node = self.cursor_node
        if node is None:
            return False
        self.post_message(self.CopyRequested(_path(node)))
        return True

    def action_copy_itself(self) -> None:
        self.copy_itself()

    def action_paste_itself(self) -> None:
        node = self.cursor_node
        self.post_message(self.PasteRequested(_path(node) if node is not None else ""))

    def action_into_folder(self) -> None:
        node = self.cursor_node
        if node is None or not node.allow_expand:
            return
        if not node.is_expanded:
            node.expand()
        elif node.children:
            self.move_cursor(node.children[0])

    def action_out_of_folder(self) -> None:
        node = self.cursor_node
        if node is None:
            return
        if node.allow_expand and node.is_expanded and node is not self.root:
            node.collapse()
        elif node.parent is not None:
            self.move_cursor(node.parent)

    def on_key(self, event: events.Key) -> None:
        """A letter, digit or sign typed goes to the entry it names, and goes no further: not to the screen's keys."""
        if event.character is None or len(event.key) != 1 or not event.character.isprintable() or event.key == " ":
            return
        event.stop()
        event.prevent_default()
        shown = list(_shown(self.root))
        at = next((i for i, node in enumerate(shown) if node is self.cursor_node), -1)
        found = self._type_ahead.next(event.character, [_name(node) for node in shown], at)
        if found is not None:
            self.move_cursor(shown[found])


def _shown(node: TreeNode[FolderEntry | None]) -> Iterator[TreeNode[FolderEntry | None]]:
    """The entries shown under `node`, top to bottom, those inside an open folder right after it."""
    for child in node.children:
        if isinstance(child.data, FolderEntry):
            yield child
            if child.is_expanded:
                yield from _shown(child)


def _path(node: TreeNode[FolderEntry | None]) -> str:
    """The entry's path, relative to the folder shown; "" for the folder itself (the tree's root)."""
    return node.data.path if isinstance(node.data, FolderEntry) else ""


def _name(node: TreeNode[FolderEntry | None]) -> str:
    return node.data.name if isinstance(node.data, FolderEntry) else ""
