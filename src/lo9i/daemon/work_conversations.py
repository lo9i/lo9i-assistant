"""The conversation that works on something, by its link: a pull request the projects page asks to address
(clients/web/src/lib/pages.ts), or a cause the health check found (`lo9i:cause/<id>`, clients/web/src/lib/doctor.ts).
The web app asks before it opens one, to go on in it. Work on a pull request is started here, one at a time: asked for
again while it runs, by another tab say, it answers with the conversation where it does."""

import asyncio
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from lo9i.core.agent import AssistantService, HandoffError, Session
from lo9i.core.config import settings
from lo9i.core.i18n import message
from lo9i.daemon.runs import Run, RunHub

_LINK = r"^(https://\S+|lo9i:cause/[0-9a-f]+)$"
_MAX_LINK = 2000
_MAX_LINKS = 100
# How long a conversation just started may take to be listed, so an app can open it.
_LISTED_SECONDS = 10
_Link = Annotated[str, Field(pattern=_LINK, max_length=_MAX_LINK)]


class WorkConversation(BaseModel):
    """None while no conversation works on it."""

    thread_id: str | None = None
    title: str = ""


class KeepWorkConversation(BaseModel):
    link: _Link
    thread_id: str = Field(min_length=1, max_length=200)


class AskForWork(BaseModel):
    link: _Link
    # The agent's command, without the slash: "claude".
    command: str
    folder: str
    text: str = Field(min_length=1)
    channel: str = "web"
    # In a new conversation, though one works on it already.
    new: bool = False


class WorkAsked(BaseModel):
    thread_id: str
    # False when its agent was already working on it, and nothing was sent.
    started: bool


class LinkWork(BaseModel):
    link: str
    status: Literal["running", "done", "failed", "stopped"]
    # When it ended, or was asked for while it runs (ISO 8601); "" when that isn't known.
    at: str


class LinksAsked(BaseModel):
    links: list[_Link] = Field(max_length=_MAX_LINKS)


class _Work:
    """Starts the work on links, and says how it goes."""

    def __init__(self, service: AssistantService, hub: RunHub) -> None:
        self._service = service
        self._hub = hub
        # Looking whether it runs and starting it is one step: two asked at once start one.
        self._starting = asyncio.Lock()

    async def state(self, link: str) -> LinkWork | None:
        found = await self._service.work_state(settings.owner_id, link)
        thread_id = found.thread_id if found else await self._service.work_thread(settings.owner_id, link)
        if thread_id and self._hub.running(thread_id):
            at = found.at if found and found.status == "running" else ""
            return LinkWork(link=link, status="running", at=at)
        return LinkWork(link=link, status=found.status, at=found.at) if found else None

    async def ask(self, asked: AskForWork) -> WorkAsked:
        """Raises HandoffError when the agent can't be handed the conversation."""
        owner = settings.owner_id
        async with self._starting:
            now = await self.state(asked.link)
            working = await self._service.work_thread(owner, asked.link)
            if working and now is not None and now.status == "running":
                return WorkAsked(thread_id=working, started=False)
            thread_id = await self._service.hand_work(owner, asked.link, asked.command, asked.folder, asked.new)
            sent = self._service.send(Session(owner, asked.channel, thread_id), asked.text)
            # No client's own: the one that asked shows it as any other does.
            run = self._hub.start(thread_id, sent, asked.channel, text=asked.text)
        await self._listed(asked.link, run)
        return WorkAsked(thread_id=thread_id, started=True)

    async def _listed(self, link: str, run: Run) -> None:
        for _ in range(_LISTED_SECONDS * 50):
            if run.finished or await self._service.work_conversation(settings.owner_id, link):
                return
            await asyncio.sleep(0.02)


def add_work_conversation_routes(app: FastAPI, service: AssistantService, hub: RunHub) -> None:
    work = _Work(service, hub)

    async def current(link: str) -> WorkConversation:
        found = await service.work_conversation(settings.owner_id, link)
        return WorkConversation(thread_id=found.thread_id, title=found.title) if found else WorkConversation()

    @app.get("/work-conversations")
    async def work_conversation(link: Annotated[str, Query(pattern=_LINK, max_length=_MAX_LINK)]) -> WorkConversation:
        return await current(link)

    @app.put("/work-conversations")
    async def keep_work_conversation(body: KeepWorkConversation) -> WorkConversation:
        """From now on `thread_id` works on `link`, in place of the one before. Answers as asking for it does: none
        until something is written there."""
        await service.keep_work_conversation(settings.owner_id, body.link, body.thread_id)
        return await current(body.link)

    @app.post("/work-conversations/work")
    async def ask_for_work(body: AskForWork) -> WorkAsked:
        """Sends `text` to the agent in the conversation that works on `link`, else in a new one handed to it in
        `folder`; nothing while its agent works on it already. 400: no plugin brings that agent, or the folder doesn't
        exist."""
        try:
            return await work.ask(body)
        except HandoffError as e:
            raise HTTPException(400, message(e)) from e

    @app.post("/work-conversations/states")
    async def work_states(body: LinksAsked) -> list[LinkWork]:
        """How the agent's latest work on each link goes; those nothing was asked for are left out. Only reads."""
        found = [await work.state(link) for link in dict.fromkeys(body.links)]
        return [state for state in found if state is not None]
