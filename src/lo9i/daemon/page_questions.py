"""Questions asked from a plugin's web page or one of Settings' (`settings:<tab>`), in its Ask card (docs/ask-card.md):
the web app draws the card over the page, so only it, not the plugin page's scripts, calls these. Each page has its
conversation (core/agent/page_questions.py); a question runs there as any message, followed as any run."""

from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from lo9i.core.agent import AssistantService, PageQuestionError
from lo9i.core.agent.session import Session
from lo9i.core.config import settings
from lo9i.core.conversation.held import from_app
from lo9i.core.i18n import message, said
from lo9i.daemon.attached import attachments_of
from lo9i.daemon.clients import ClientRegistry
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_ID_HEADER

# The card is part of the web app, so its questions come from its channel.
CHANNEL = "web"


class PageConversation(BaseModel):
    """None until the page's first question, and after a new conversation was asked for."""

    thread_id: str | None


class PageQuestionStarted(BaseModel):
    thread_id: str
    run_id: str


def add_page_question_routes(app: FastAPI, service: AssistantService, hub: RunHub, clients: ClientRegistry) -> None:
    @app.get("/pages/{name}/conversation")
    async def page_conversation(name: str) -> PageConversation:
        return PageConversation(thread_id=await service.page_conversation(settings.owner_id, name))

    @app.delete("/pages/{name}/conversation")
    async def new_page_conversation(name: str, request: Request) -> PageConversation:
        """The page's next question starts a new conversation; the one before stays, off the lists as it was."""
        clients.off_thread(request.headers.get(CLIENT_ID_HEADER, ""))
        await service.new_page_conversation(settings.owner_id, name)
        return PageConversation(thread_id=None)

    @app.post("/pages/{name}/questions")
    async def ask_from_page(
        name: str,
        request: Request,
        text: Annotated[str, Form()] = "",
        context: Annotated[str, Form(max_length=20_000)] = "",
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> PageQuestionStarted:
        """Sends the question, and the files sent with it, to the page's conversation, a new one the first time.
        `context`: what the page says it shows (its network, its last scan), a summary, cut to MAX_CONTEXT. 400:
        neither text nor files. 404: there's no such page."""
        if not text.strip() and not files:
            raise HTTPException(400, said("Write a message or attach a file."))
        attachments = await attachments_of(files)
        try:
            thread_id = await service.page_question_thread(settings.owner_id, name)
        except PageQuestionError as e:
            raise HTTPException(404, message(e)) from e
        client_id = request.headers.get(CLIENT_ID_HEADER, "")
        clients.on_thread(client_id, thread_id)
        session = Session(settings.owner_id, CHANNEL, thread_id, from_app(client_id))
        events = service.ask_from_page(session, name, text, context, attachments)
        run = hub.start(thread_id, events, CHANNEL, client_id, text)
        return PageQuestionStarted(thread_id=thread_id, run_id=run.id)
