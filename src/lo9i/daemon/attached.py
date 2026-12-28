"""Files a client sends with a message, as multipart uploads."""

from collections.abc import Sequence

from fastapi import UploadFile

from lo9i.core.attachments import Attachment


async def attachments_of(files: Sequence[UploadFile] | None) -> list[Attachment]:
    """The files of a request, read whole, for the message they came with."""
    return [await _attachment(f) for f in files or []]


async def _attachment(upload: UploadFile) -> Attachment:
    data = await upload.read()
    return Attachment(
        name=upload.filename or "file", media_type=upload.content_type or "application/octet-stream", data=data
    )
