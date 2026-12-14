from abc import ABC, abstractmethod
from collections.abc import Collection
from dataclasses import dataclass, field

from langchain_core.runnables import RunnableConfig
from langgraph.store.base import BaseStore

from lo9i.core.approval_log.log import ApprovalLog
from lo9i.core.bus import EventBus
from lo9i.core.conversation.meanings import SimilarConversations
from lo9i.core.conversation.past_outputs import PastOutputs
from lo9i.core.conversation.search import MessageIndex
from lo9i.core.memory.recall import MemoryRecall
from lo9i.core.outbox import Outbox
from lo9i.core.secret_store import SecretBox
from lo9i.core.session_approvals import SessionApprovals
from lo9i.core.subagent_steps import SubagentAnswer

# The channel scheduled jobs run on.
UNATTENDED_CHANNEL = "worker"


class Subagents(ABC):
    """Runs a task in a subagent of its own and returns its answer, with the steps it took
    (core/subagent.py). A base class, not a Protocol: tools validate the context with pydantic, which can't
    check a Protocol."""

    @abstractmethod
    async def run(
        self,
        task: str,
        context: "Context",
        call_id: str,
        plugins: Collection[str],
        agent: str = "",
        tainted_by: str = "",
    ) -> SubagentAnswer:
        """`call_id`: the delegate call's, which the subagent's tool events name. `plugins`: those the
        conversation loaded (core/plugin_loading.py) and those the delegate call named, whose read-only tools the
        subagent gets. `agent`: a named subagent a plugin brings (core/mcp/subagents.py), "" for the general one; an
        unknown one raises UnknownSubagentError. `tainted_by`: the outside content the delegating run read
        (core/untrusted.py), which the subagent starts tainted by; "" for none."""

    @abstractmethod
    def readable_plugins(self) -> set[str]:
        """The plugins with read-only tools, which a subagent can be given."""


class BackgroundSubagentStarts(ABC):
    """Sends a subagent off to work in the background (core/background_subagents/). A base class for the same reason
    as Subagents."""

    @abstractmethod
    async def start(
        self,
        task: str,
        user_id: str,
        thread_id: str,
        channel: str,
        plugins: Collection[str],
        agent: str = "",
        tainted_by: str = "",
    ) -> str:
        """Its id. It works for the conversation `thread_id`, which its answer goes back to when it ends. `plugins`,
        `agent` and `tainted_by` as in Subagents.run; an unknown agent raises UnknownSubagentError."""


class McpStarts(ABC):
    """Waits for an MCP server that's starting (core/mcp/hub.py). A base class for the same reason as
    Subagents."""

    @abstractmethod
    async def started(self, name: str, timeout: float) -> str:
        """Waits up to `timeout` seconds while the server is connecting or retrying, and returns its status
        then: connected, connecting, failed, needs_sign_in, idle (on demand and stopped),
        or off when it isn't running."""


@dataclass
class Context:
    """Per-run values passed to graph nodes and tools. Not stored in checkpoints."""

    user_id: str
    channel: str
    # For tools whose changes the store doesn't see (skills are files).
    bus: EventBus | None = field(default=None, compare=False)
    # For messages the agent starts itself (send_message).
    outbox: Outbox | None = field(default=None, compare=False)
    # For tools that use an account's password or token.
    secrets: SecretBox | None = field(default=None, compare=False)
    # For searching past conversations.
    search: MessageIndex | None = field(default=None, compare=False)
    # For reading whole a tool output the search found.
    past_outputs: PastOutputs | None = field(default=None, compare=False)
    # For searching saved facts and episodes by meaning.
    recall: MemoryRecall | None = field(default=None, compare=False)
    # For routing from the inbox: the conversations closest in meaning to a message.
    similar: SimilarConversations | None = field(default=None, compare=False)
    # For delegate. None inside a subagent, so subagents don't start their own.
    subagents: Subagents | None = field(default=None, compare=False)
    # For delegate in the background. None inside a subagent, and where nobody would hear its end (scheduled runs).
    background: BackgroundSubagentStarts | None = field(default=None, compare=False)
    # For offer_plugin, which waits for the server the user just installed.
    mcp: McpStarts | None = field(default=None, compare=False)
    # An unattended run whose approvals are sent to the user (core/approvals.py) instead of denied.
    forwards_approvals: bool = False
    # The tools the user approved for the rest of a conversation (core/session_approvals.py).
    session_approvals: SessionApprovals | None = field(default=None, compare=False)
    # Where approvals decided without asking are recorded (core/approval_log/), and list_approvals reads them.
    approval_log: ApprovalLog | None = field(default=None, compare=False)

    @property
    def unattended(self) -> bool:
        """Scheduled runs: nobody is watching them."""
        return self.channel == UNATTENDED_CHANNEL


def require_secrets(context: Context) -> SecretBox:
    """The service always passes its secrets to runs (`core/agent/runs.py`)."""
    if context.secrets is None:
        raise RuntimeError("The run was started without the secrets.")
    return context.secrets


def require_search(context: Context) -> MessageIndex:
    """The service always passes its search index to runs (`core/agent/runs.py`)."""
    if context.search is None:
        raise RuntimeError("The run was started without the search index.")
    return context.search


def require_past_outputs(context: Context) -> PastOutputs:
    """The service always passes them to runs (`core/agent/runs.py`)."""
    if context.past_outputs is None:
        raise RuntimeError("The run was started without the past tool outputs.")
    return context.past_outputs


def require_recall(context: Context) -> MemoryRecall:
    """The service always passes its memory search to runs (`core/agent/runs.py`)."""
    if context.recall is None:
        raise RuntimeError("The run was started without the memory search.")
    return context.recall


# In a run's configurable, the conversation it works for when its thread isn't the conversation's: a background
# subagent's (core/background_subagents/).
CONVERSATION_ID = "conversation_id"


def thread_of(config: RunnableConfig) -> str:
    """The id of the conversation a run is in."""
    configurable = config.get("configurable") or {}
    return configurable.get(CONVERSATION_ID) or configurable.get("thread_id", "")


def require_store(store: BaseStore | None) -> BaseStore:
    """The graph's store. The graph is always compiled with one (`core/graph.py`)."""
    if store is None:
        raise RuntimeError("The graph was compiled without a store.")
    return store
