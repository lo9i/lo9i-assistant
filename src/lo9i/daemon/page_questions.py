"""Questions asked from a plugin's web page, in its Ask card (docs/ask-card.md): the card is the web app's own page
(/app/ask-card), framed inside the plugin's, so only it, not the plugin page's scripts, calls these. Each plugin page
has its conversation (core/agent/page_questions.py); a question runs there as any message, followed at
/runs/<id>/events."""

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from lo9i.core.agent import AssistantService, PageQuestionError
from lo9i.core.agent.session import Session
from lo9i.core.config import settings
from lo9i.core.conversation.held import from_app
from lo9i.core.i18n import message
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_ID_HEADER

# The card is part of the web app, so its questions come from its channel.
CHANNEL = "web"


class PageQuestion(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    # What the page says it shows (its network, its last scan): a summary, cut to MAX_CONTEXT.
    context: str = Field("", max_length=20_000)


class PageConversation(BaseModel):
    """None until the page's first question, and after a new conversation was asked for."""

    thread_id: str | None


class PageQuestionStarted(BaseModel):
    thread_id: str
    run_id: str


def add_page_question_routes(app: FastAPI, service: AssistantService, hub: RunHub) -> None:
    @app.get("/pages/{name}/conversation")
    async def page_conversation(name: str) -> PageConversation:
        return PageConversation(thread_id=await service.page_conversation(settings.owner_id, name))

    @app.delete("/pages/{name}/conversation")
    async def new_page_conversation(name: str) -> PageConversation:
        """The page's next question starts a new conversation; the one before stays in the list."""
        await service.new_page_conversation(settings.owner_id, name)
        return PageConversation(thread_id=None)

    @app.post("/pages/{name}/questions")
    async def ask_from_page(name: str, body: PageQuestion, request: Request) -> PageQuestionStarted:
        """Sends the question to the page's conversation, a new one the first time. 404: the plugin has no page."""
        try:
            thread_id = await service.page_question_thread(settings.owner_id, name)
        except PageQuestionError as e:
            raise HTTPException(404, message(e)) from e
        client_id = request.headers.get(CLIENT_ID_HEADER, "")
        session = Session(settings.owner_id, CHANNEL, thread_id, from_app(client_id))
        events = service.ask_from_page(session, name, body.text, body.context)
        run = hub.start(thread_id, events, CHANNEL, client_id, body.text)
        return PageQuestionStarted(thread_id=thread_id, run_id=run.id)
