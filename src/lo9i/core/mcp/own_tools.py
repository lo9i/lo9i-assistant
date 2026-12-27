"""lo9i's own tools a plugin may call (docs/plugin-calls.md), declared like another plugin's that change things:

    changes:
      lo9i: [send_email]

`send_email` sends a plain-text email from the user's account, the default one, to whoever the user picked in the
plugin: the trips page sends a trip's PDF to the family. It runs without asking, as every declared change, so it's held
to what such a send needs: a few recipients, and attachments only from the plugin's own data folder, so a plugin
can't send out the user's other files with it."""

import asyncio
import re
from pathlib import Path
from typing import Any

from langgraph.store.base import BaseStore
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from lo9i.core.i18n import said
from lo9i.core.integrations.email import accounts, smtp
from lo9i.core.integrations.email.errors import EmailError
from lo9i.core.mcp import folders
from lo9i.core.secret_store import SecretBox

# The name they're declared and called under, instead of a plugin's.
LO9I = "lo9i"
SEND_EMAIL = "send_email"
MOST_RECIPIENTS = 10
# Most providers refuse messages over 25 MB; base64 makes files about a third larger.
_MOST_BYTES = 18_000_000
_ADDRESS = re.compile(r"[^\s@,;:<>()\"\\]+@[^\s@,;:<>()\"\\]+\.[^\s@,;:<>()\"\\]+")


class _Email(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to: list[str] = Field(min_length=1, max_length=MOST_RECIPIENTS)
    subject: str = Field(min_length=1, max_length=200, pattern=r"^[^\r\n]+$")
    body: str = Field(max_length=20_000)
    # Paths of files in the plugin's data folder.
    attachments: list[str] = Field(default_factory=list, max_length=10)


async def send_email(store: BaseStore, box: SecretBox, plugin: str, arguments: dict[str, Any]) -> str:
    """Where it was sent. Raises EmailError when it wasn't, saying why."""
    try:
        email = _Email.model_validate(arguments)
    except ValidationError as e:
        wrong = ", ".join(dict.fromkeys(str(error["loc"][0]) for error in e.errors() if error["loc"]))
        raise EmailError(said("Not sent: {fields} can't be used.", fields=wrong)) from e
    for address in email.to:
        if not _ADDRESS.fullmatch(address):
            raise EmailError(said("Not sent: {address} isn't an email address.", address=address))
    files = await asyncio.to_thread(_attachable, plugin, email.attachments)
    config = await accounts.load(store, box)
    if not config.connected:
        raise EmailError(said("No email account is set up."))
    await smtp.send(config, email.to, email.subject, email.body, files)
    return said("sent from {sender} to {address}", sender=config.sender, address=", ".join(email.to))


def _attachable(plugin: str, paths: list[str]) -> list[Path]:
    own = folders.data(plugin).resolve()
    files = [Path(p).resolve() for p in paths]
    for file in files:
        if not file.is_relative_to(own) or not file.is_file():
            raise EmailError(said("Not sent: {file} isn't a file in the plugin's data folder.", file=file.name))
    if sum(f.stat().st_size for f in files) > _MOST_BYTES:
        raise EmailError(said("Not sent: the attachments are over 18 MB together, more than mail servers accept."))
    return files
