"""The conversation that works on something, by its link: a pull request the projects page asks to address
(clients/web/src/lib/pages.ts), or a cause the health check found (`lo9i:cause/<id>`, clients/web/src/lib/doctor.ts).
The web app asks before it opens one, to go on in it."""

from typing import Annotated

from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

from lo9i.core.agent import AssistantService
from lo9i.core.config import settings

_LINK = r"^(https://\S+|lo9i:cause/[0-9a-f]+)$"
_MAX_LINK = 2000


class WorkConversation(BaseModel):
    """None while no conversation works on it."""

    thread_id: str | None = None
    title: str = ""


class KeepWorkConversation(BaseModel):
    link: str = Field(pattern=_LINK, max_length=_MAX_LINK)
    thread_id: str = Field(min_length=1, max_length=200)


def add_work_conversation_routes(app: FastAPI, service: AssistantService) -> None:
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
