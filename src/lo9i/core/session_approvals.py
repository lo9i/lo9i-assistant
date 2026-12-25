"""Tools the user approved for the rest of a conversation's session ("Approve for this session"): later calls of the
same tool there aren't asked again until the daemon restarts. Kept in memory only, on purpose."""


class SessionApprovals:
    """The tools approved per conversation."""

    def __init__(self) -> None:
        self._tools: dict[str, set[str]] = {}

    def grant(self, thread_id: str, tool: str) -> None:
        self._tools.setdefault(thread_id, set()).add(tool)

    def forget(self, thread_id: str) -> None:
        self._tools.pop(thread_id, None)

    def granted(self, thread_id: str, tool: str) -> bool:
        return tool in self._tools.get(thread_id, ())
