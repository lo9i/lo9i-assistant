"""Anonymous conversations: nothing in one sticks. The model gets nothing lo9i remembers and can't save or search memory
there (core/memoryless.py, conversation/prompt.py), nothing learns from it or indexes it, routing never picks it, and
all it kept is deleted when the user closes or deletes it, or leaves it idle (core/agent/anonymous.py).

What makes one anonymous is its id, so everything that handles a conversation knows without looking it up, and one
can't become an ordinary conversation, or the other way around."""

import re
from uuid import uuid4

_ID = re.compile(r":anon-[0-9a-f]{12}$")


def new_id(user_id: str) -> str:
    """A new anonymous conversation's id. Like any conversation, it's saved, and listed, once it has a message."""
    return f"{user_id}:anon-{uuid4().hex[:12]}"


def is_anonymous(thread_id: str) -> bool:
    return _ID.search(thread_id) is not None
