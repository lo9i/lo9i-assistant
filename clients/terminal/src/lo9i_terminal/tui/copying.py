"""What Ctrl+C copies besides selected text: a widget that has something of its own to copy (the folder screen's tree,
its entry under the cursor) takes Ctrl+C before it quits the app (`App.action_copy_or_quit`)."""

from typing import Protocol, runtime_checkable


@runtime_checkable
class CopiesItself(Protocol):
    def copy_itself(self) -> bool:
        """Copies what it shows picked; False when there's nothing to copy, so Ctrl+C goes on as usual."""
        ...
