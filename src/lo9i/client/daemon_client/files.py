import builtins

from lo9i.client.daemon_client.paging import page_params
from lo9i.client.daemon_client.transport import Transport
from lo9i.core.agent import FileUnavailableError, UploadedFile


class FilesApi:
    """The files in the user's conversations: the ones they sent and the ones tool results brought."""

    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    async def list(self, query: str = "", offset: int = 0, limit: int | None = None) -> list[UploadedFile]:
        """Newest first: those matching `query`, from `offset`, at most `limit` (all without it)."""
        params = page_params(offset, limit) | ({"q": query} if query else {})
        return [UploadedFile(**f) for f in await self._transport.request("GET", "/files", params=params)]

    async def of_conversation(self, thread_id: str) -> builtins.list[UploadedFile]:
        """Those in one conversation, newest first."""
        return [UploadedFile(**f) for f in await self._transport.request("GET", f"/conversations/{thread_id}/files")]

    async def count(self, query: str = "") -> int:
        """How many files match `query`."""
        params = {"q": query} if query else {}
        return (await self._transport.request("GET", "/files/count", params=params))["total"]

    async def delete(self, paths: builtins.list[str]) -> builtins.list[str]:
        """Deletes those files from disk; returns the paths deleted (not those the list doesn't have)."""
        return (await self._transport.request("POST", "/files/delete", json={"paths": paths}))["deleted"]

    async def content(self, file: UploadedFile) -> bytes:
        """The file's bytes, to open or save. Raises FileUnavailableError."""
        errors = {404: FileUnavailableError}
        return await self._transport.content("/files/content", params={"path": file.path}, errors=errors)
