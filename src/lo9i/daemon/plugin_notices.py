"""A plugin telling the user something itself (core/mcp/notices.py, docs/plugin-notices.md): its processes send the
token the daemon gave them, which reaches only this route, and only for their own plugin (daemon/auth.py). A trusted
client (the Unix socket) may send one for any plugin that declares `notify: true`."""

from dataclasses import asdict

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from lo9i.core.agent import AssistantService
from lo9i.core.i18n import said
from lo9i.core.mcp import notices, servers
from lo9i.core.mcp.servers import McpServerError
from lo9i.daemon.auth import is_trusted, plugin_of


class Notice(BaseModel):
    text: str = Field(min_length=1, max_length=notices.MOST_CHARS)
    # Where it goes: chat channels by name (telegram, slack...) and `email`, each on its own.
    channels: list[str] = Field(min_length=1, max_length=10)
    # The email's subject; its text's first line when empty.
    subject: str = Field("", max_length=200)
    # One of the user's own addresses; their default account's when empty.
    email_to: str = Field("", max_length=320)


class NoticeDelivery(BaseModel):
    channel: str
    ok: bool
    detail: str


class NoticeSent(BaseModel):
    deliveries: list[NoticeDelivery]


def add_plugin_notice_routes(app: FastAPI, service: AssistantService) -> None:
    @app.post("/plugins/{name}/notices")
    async def send_notice(name: str, body: Notice, request: Request) -> NoticeSent:
        """Each channel's delivery, whether it went or why not. 403: another plugin's token; 404: no such plugin
        on, or one that doesn't declare `notify: true`."""
        if not is_trusted(request) and plugin_of(request) != name:
            raise HTTPException(403, said("A plugin's token sends only its own notices."))
        try:
            server = await servers.load(service.store, name)
        except McpServerError as e:
            raise HTTPException(404, str(e)) from e
        if not server.enabled or not server.notify:
            raise HTTPException(404, said("{name} isn't on, or doesn't send notices.", name=name))
        done = await notices.deliver(
            service.outbox, service.store, service.secrets, name, body.text, body.channels, body.subject, body.email_to
        )
        return NoticeSent(deliveries=[NoticeDelivery(**asdict(d)) for d in done])
