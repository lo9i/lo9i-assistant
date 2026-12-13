"""Plugins telling the user something themselves (docs/plugin-notices.md): an alert from work they do on their own,
like the hosts plugin's health checks, with no conversation to tell it in. A plugin that declares `notify: true` in its
server.yaml has its processes (its MCP server, its page, its channel) get the daemon's address and a token of its own
(`with_notices`), which reaches only `POST /plugins/<name>/notices` (daemon/auth.py, daemon/api.py). Each notice goes
to the channels it names, each on its own, and says how each went:

- a chat channel (telegram, slack, whatsapp...): to the user's own chat on it, as the assistant's `send_message` does
  (core/outbox.py), recorded as sent there, so the assistant knows of it in that conversation;
- `email`: from the user's default email account, to one of the user's own addresses (that account's, by default).
  Nobody else: a plugin never writes to others this way.

A channel that fails doesn't keep the others from going; its delivery says why. The token is an HMAC of the plugin's
name with a key made when the daemon starts, so the processes the daemon starts get a working one, and every earlier
one stops working with a restart."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from langgraph.store.base import BaseStore

from lo9i.core.config import settings
from lo9i.core.conversation import sent
from lo9i.core.i18n import said
from lo9i.core.integrations.email import accounts, smtp
from lo9i.core.integrations.email.errors import EmailError
from lo9i.core.mcp.servers import McpServer
from lo9i.core.outbox import DeliveryError, Outbox
from lo9i.core.secret_store import SecretBox

URL_ENV = "LO9I_URL"
PLUGIN_ENV = "LO9I_PLUGIN"
TOKEN_ENV = "LO9I_PLUGIN_TOKEN"
EMAIL = "email"
# The longest notice: an alert, not a report.
MOST_CHARS = 4000

_KEY = secrets.token_bytes(32)


def parse(value: object) -> bool:
    """Raises ValueError for anything but true or false."""
    if value is None:
        return False
    if not isinstance(value, bool):
        raise ValueError(said("its notify must be true or false"))
    return value


def token(plugin: str) -> str:
    return f"{plugin}.{_mac(plugin)}"


def plugin_for(given: str) -> str | None:
    """The plugin a token was made for; None for anything else."""
    plugin, dot, mac = given.rpartition(".")
    if not dot or not plugin or not hmac.compare_digest(mac, _mac(plugin)):
        return None
    return plugin


def _mac(plugin: str) -> str:
    return hmac.new(_KEY, plugin.encode(), hashlib.sha256).hexdigest()


def with_notices(server: McpServer) -> McpServer:
    """The server with the daemon's address and its token in its env, when it declares `notify: true`."""
    if not server.notify:
        return server
    env = {URL_ENV: f"http://127.0.0.1:{settings.daemon_port}", PLUGIN_ENV: server.name, TOKEN_ENV: token(server.name)}
    return replace(server, env={**server.env, **env})


@dataclass(frozen=True)
class Delivery:
    channel: str
    ok: bool
    # Where it went, or why it didn't.
    detail: str


async def deliver(
    outbox: Outbox,
    store: BaseStore,
    box: SecretBox,
    plugin: str,
    text: str,
    channels: list[str],
    subject: str = "",
    email_to: str = "",
) -> list[Delivery]:
    """Each channel's delivery, in the order given, once each."""
    done = []
    for channel in dict.fromkeys(c.strip().lower() for c in channels if c.strip()):
        if channel == EMAIL:
            done.append(await _email(store, box, plugin, text, subject, email_to))
        else:
            done.append(await _chat(outbox, store, channel, text))
    return done


async def _chat(outbox: Outbox, store: BaseStore, channel: str, text: str) -> Delivery:
    try:
        ids = await outbox.send(channel, text)
    except DeliveryError as e:
        return Delivery(channel, False, str(e))
    await sent.record(store, settings.owner_id, channel, text, datetime.now(UTC))
    return Delivery(channel, True, said("sent to your chat ({count} message(s))", count=len(ids)))


async def _email(store: BaseStore, box: SecretBox, plugin: str, text: str, subject: str, to: str) -> Delivery:
    try:
        config = await accounts.load(store, box)
        if not config.connected:
            return Delivery(EMAIL, False, said("No email account is set up."))
        own = {c.sender.lower() for c in await accounts.list_accounts(store)}
        address = (to.strip() or config.sender).lower()
        if address not in own:
            return Delivery(EMAIL, False, said("{address} isn't one of your own addresses.", address=address))
        title = subject.strip() or text.strip().splitlines()[0][:120]
        await smtp.send(config, [address], title, f"{text.strip()}\n\n— {plugin}")
    except EmailError as e:
        return Delivery(EMAIL, False, str(e))
    return Delivery(EMAIL, True, said("sent from {sender} to {address}", sender=config.sender, address=address))
