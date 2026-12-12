"""When the assistant's model answered: kept on its reply, in `response_metadata`, which no model call sends, so history
shows each tool call with the time it started, as the apps show it live (ToolStarted.at), and each reply
with its time."""

from datetime import datetime

from langchain_core.messages import AIMessage

CALLED_AT = "lo9i_called_at"


def stamp(message: AIMessage, at: datetime) -> None:
    """Keeps `at` on a reply."""
    message.response_metadata[CALLED_AT] = at.isoformat()


def of(message: AIMessage) -> str:
    """When the model answered with the reply, as ISO 8601; "" for one from before it was kept."""
    return str(message.response_metadata.get(CALLED_AT, ""))
