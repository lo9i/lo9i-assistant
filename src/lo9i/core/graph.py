import asyncio
from collections.abc import Awaitable, Callable, Collection, Sequence
from datetime import UTC, datetime
from typing import Any, Protocol, cast

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolCall, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.prebuilt.tool_node import AsyncToolCallWrapper, ToolCallRequest
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore
from langgraph.types import Send

from lo9i.core import plugin_loading
from lo9i.core.attachments import hydrate
from lo9i.core.config import settings
from lo9i.core.context import Context, require_store, thread_of
from lo9i.core.conversation import called_at, checks, failed, own_model
from lo9i.core.conversation.backup_replies import reply_with_backups
from lo9i.core.conversation.cut_replies import dropped_reply, led_by, whole_reply
from lo9i.core.conversation.dispatch import build_classifier
from lo9i.core.conversation.dispatch_nodes import ASK, DISPATCH, SEND, dispatch_nodes
from lo9i.core.conversation.epochs import (
    compact,
    is_idle,
    is_renamed,
    is_repinned,
    is_reworded,
    is_too_large,
    open_epoch,
    reopen,
    usage_anchor,
)
from lo9i.core.conversation.oversized import ConversationTooLargeError, shrink, shrunk_already
from lo9i.core.conversation.routed import without_routed
from lo9i.core.conversation.summary import Summarizer
from lo9i.core.conversation.trim import trim_update, trimmed
from lo9i.core.conversation.unanswered import answered
from lo9i.core.llm import build_llm, metered
from lo9i.core.llm.backups import BackupModels
from lo9i.core.llm.choice import ModelChoice, prompt_cache_minutes
from lo9i.core.llm.errors import StreamBrokenError, provider_failed, too_large
from lo9i.core.llm.providers import IMAGES_IN_TOOL_RESULTS, WITHOUT_PDFS
from lo9i.core.memoryless import loadable, offered, without_memory
from lo9i.core.secret_store import SecretBox
from lo9i.core.storage import Storage
from lo9i.core.tainted import guarded
from lo9i.core.tools import approval, tools_for
from lo9i.core.tools.registry import offered_tools
from lo9i.core.usage.meter import TokenMeter
from lo9i.core.voice.spoken import without_spoken

Node = Callable[..., Awaitable[dict]]


class AgentState(MessagesState):
    # The system prompt is built when an epoch starts and reused unchanged until the
    # next one, so the prompt prefix stays byte-identical and the cache keeps hitting.
    system_prompt: str
    epoch_start: int
    epoch_summary: str
    epoch_started_at: str
    last_activity: str
    # Reported token count of the last model call. Cleared when an epoch starts.
    usage_anchor: dict | None
    # When the last model call was, and before which message tool results are sent as stubs
    # (conversation/trim.py).
    last_model_call: str
    trimmed_before: int
    # The name in this epoch's system prompt; a rename starts a new epoch.
    assistant_name: str
    # Where a message in the inbox is going on while it's being routed (conversation/dispatch_nodes.py).
    dispatching: dict | None
    # The inbox's quick exchange in progress: the index of its first message and the user's turns in it.
    inbox_exchange: dict | None
    # The skills pinned to this conversation when the epoch started (conversation/pinned.py), in full in
    # its system prompt; pinning or unpinning one starts a new epoch.
    pinned_skills: list[str]
    # A digest of the prompt texts the user can edit (conversation/prompt_edits.py) this epoch's system
    # prompt was built with; an edit starts a new epoch.
    prompt_texts: str
    # Definitions of the plugins' tools this epoch offers (core/plugin_tools.py): load_tools, the task tools
    # and the tools of the plugins it loaded, which change only when it loads one (_loaded_node). When the
    # plugins' tools change, the next user message starts a new epoch, or right after offer_plugin when the
    # user installed a server.
    mcp_tools: list[dict[str, Any]]
    # The plugins whose tools this epoch loaded (core/plugin_loading.py). A new epoch at the same point keeps
    # them; one that summarizes keeps those its kept turns called (_kept_plugins).
    loaded_plugins: list[str]
    # Each plugin with tools and their names, as this epoch's system prompt lists them.
    plugin_tools: dict[str, list[str]]
    # The last model call was refused as too large, and how many messages there were when the conversation was
    # last shrunk for it (conversation/oversized.py), so it's shrunk once before a call is given up on.
    request_too_large: bool
    shrunk_at: int
    # The model the conversation answers with: the main model, or the one the user picked for it
    # (conversation/own_model.py).
    model: str
    # The backup model that answered for it this run, once it said so (conversation/backup_replies.py).
    answered_by: str


Graph = CompiledStateGraph[AgentState, Context, AgentState, AgentState]


class McpTools(Protocol):
    """Tools from plugins, which come and go while the daemon runs (`core/plugin_tools.py`)."""

    def definitions(self, loaded: Collection[str]) -> list[dict[str, Any]]: ...

    def catalog(self) -> dict[str, list[str]]: ...

    def plugin_of(self, name: str) -> str | None: ...

    def read_only_definitions(self) -> list[dict[str, Any]]: ...

    def tool(self, name: str) -> BaseTool | None: ...

    def offered(self, name: str) -> bool: ...

    def unavailable(self, name: str) -> str: ...


class PluginPicks(Protocol):
    """The plugins a message probably needs, among those not loaded yet (`core/plugin_router/router.py`)."""

    async def pick(self, messages: Sequence[BaseMessage], deferred: plugin_loading.Catalog) -> set[str]: ...


def build_graph(
    storage: Storage,
    choice: ModelChoice,
    summarizer: Summarizer,
    mcp: McpTools,
    secrets: SecretBox | None = None,
    router: PluginPicks | None = None,
) -> Graph:
    """`secrets`: where the backup models' keys are read (llm/backups.py); without it, a failed call isn't tried
    with them. `router`: loads the plugins a message probably needs before the model answers; without it they load
    only when asked for."""
    tools = tools_for(settings.toolsets)
    builder = StateGraph(AgentState, context_schema=Context)
    builder.add_node("epoch", _epoch_node(summarizer, mcp, choice, router))
    # The groups loaded on demand come with the plugins' tools (core/plugin_tools.py); every tool runs.
    core_tools = offered_tools(settings.toolsets)
    meter = TokenMeter(storage.usage, "reply")
    models = _reply_models(choice, meter)
    backups = BackupModels(storage.store, secrets, choice, meter) if secrets else None
    builder.add_node("agent", _agent_node(models, core_tools, choice, backups))
    calls = without_memory(asking_for_calls(guarded(mcp_calls(mcp))))
    builder.add_node("tools", ToolNode(tools, awrap_tool_call=calls))
    builder.add_node("installed", _loaded_node(mcp))
    builder.add_node("shrink", _shrink_node(summarizer, mcp))
    dispatch = dispatch_nodes(build_classifier(choice, storage.usage), then="epoch")
    builder.add_node(DISPATCH, dispatch[DISPATCH], destinations=("epoch", ASK, SEND))
    builder.add_node(ASK, dispatch[ASK], destinations=(SEND,))
    builder.add_node(SEND, dispatch[SEND], destinations=(END,))
    builder.add_edge(START, DISPATCH)
    builder.add_edge("epoch", "agent")
    builder.add_conditional_edges("agent", _after_agent(each_tool_call("tools")), ["tools", "shrink", END])
    builder.add_edge("tools", "installed")
    builder.add_edge("shrink", "agent")
    builder.add_edge("installed", "agent")
    return builder.compile(checkpointer=storage.checkpointer, store=storage.store)


def _reply_models(choice: ModelChoice, meter: TokenMeter) -> Callable[[str], BaseChatModel]:
    """The models replies are written with, by id: the main model, built now, and those conversations picked
    (conversation/own_model.py), each built the first time it's used."""
    built = {choice.model: metered(build_llm(choice, choice.model), meter)}

    def _model(model: str) -> BaseChatModel:
        model = model or choice.model
        if model not in built:
            built[model] = metered(build_llm(choice, model), meter)
        return built[model]

    return _model


def _epoch_node(summarizer: Summarizer, mcp: McpTools, choice: ModelChoice, router: PluginPicks | None = None) -> Node:
    """Runs once per user message: opens the first epoch, or starts a new one when needed, and trims old
    tool results once the model's prompt cache has expired. Says which model the conversation answers with."""
    cache_minutes = prompt_cache_minutes(choice)

    async def _epoch(state: AgentState, runtime: Runtime[Context], config: RunnableConfig) -> dict:
        now = datetime.now(UTC)
        thread_id = config.get("configurable", {})["thread_id"]
        user_id, store = runtime.context.user_id, require_store(runtime.store)
        model = await own_model.for_run(store, user_id, thread_id, choice.provider) or choice.model
        trim = trim_update(state, now, cache_minutes)
        catalog = loadable(mcp.catalog(), thread_id)
        update = await _epoch_update(
            cast(AgentState, {**state, **trim}), runtime, thread_id, summarizer, mcp, catalog, now
        )
        if "system_prompt" in update:
            named = await _named_plugins(state, runtime, catalog)
            update |= await _plugins_update(state, update, mcp, catalog, named)
        if router is not None and not runtime.context.unattended:
            update |= await _picked_update(cast(AgentState, {**state, **update}), router, mcp, catalog)
        return {**trim, **update, "model": model, "answered_by": "", "last_activity": now.isoformat()}

    return _epoch


async def _epoch_update(
    state: AgentState,
    runtime: Runtime[Context],
    thread_id: str,
    summarizer: Summarizer,
    mcp: McpTools,
    catalog: dict[str, list[str]],
    now: datetime,
) -> dict:
    user_id, store = runtime.context.user_id, require_store(runtime.store)
    if not state.get("system_prompt"):
        return await open_epoch(store, user_id, thread_id, now, catalog, messages=state["messages"])
    if own_model.changed_since(state["messages"], state.get("epoch_start", 0)):
        return await _model_changed(state, store, user_id, thread_id, summarizer, now, catalog)
    if is_idle(state, now) or is_too_large(state):
        update = await compact(state, store, user_id, thread_id, summarizer, now, catalog)
        if update:
            return update
    if await _prompt_changed(state, store, user_id, thread_id, mcp, catalog):
        return await reopen(state, store, user_id, thread_id, now, catalog)
    return {}


async def _model_changed(
    state: AgentState,
    store: BaseStore,
    user_id: str,
    thread_id: str,
    summarizer: Summarizer,
    now: datetime,
    catalog: dict[str, list[str]],
) -> dict:
    """The user changed the conversation's model since the epoch started: a new one starts at this message, with
    everything before summarized, so the model it changed to gets the summary instead of the earlier messages."""
    update = await compact(state, store, user_id, thread_id, summarizer, now, catalog, keep_turns=1)
    return update or await reopen(state, store, user_id, thread_id, now, catalog)


async def _plugins_update(
    state: AgentState, epoch: dict, mcp: McpTools, catalog: dict[str, list[str]], named: set[str]
) -> dict:
    """The plugins' tools a new epoch starts with: its pinned skills' plugins, those it keeps and those `named`."""
    pinned = await plugin_loading.skill_plugins(epoch["pinned_skills"])
    wanted = {*_kept_plugins(state, epoch, mcp), *pinned, *named}
    loaded = sorted(plugin for plugin in wanted if plugin in catalog)
    return {"loaded_plugins": loaded, "mcp_tools": mcp.definitions(loaded), "plugin_tools": catalog}


async def _named_plugins(state: AgentState, runtime: Runtime[Context], catalog: dict[str, list[str]]) -> set[str]:
    """A scheduled run's: the plugins its job names in its message, so it doesn't spend a step loading them."""
    if not runtime.context.unattended or not state["messages"]:
        return set()
    return await plugin_loading.named(state["messages"][-1].text, catalog)


async def _picked_update(state: AgentState, router: PluginPicks, mcp: McpTools, catalog: dict[str, list[str]]) -> dict:
    """Loads the plugins the router picks for the user's message, as load_tools would, over those already loaded."""
    before = state.get("loaded_plugins", [])
    deferred = {plugin: tools for plugin, tools in catalog.items() if plugin not in before}
    epoch = without_routed(state["messages"][state.get("epoch_start", 0) :])
    picked = await router.pick(epoch, deferred)
    if not picked:
        return {}
    loaded = sorted({*before, *picked})
    return {"loaded_plugins": loaded, "mcp_tools": mcp.definitions(loaded)}


def _kept_plugins(state: AgentState, epoch: dict, mcp: McpTools) -> set[str]:
    """At the same point (nothing summarized, `epoch_start` stays) the plugins loaded before; after a summary,
    those whose tools the turns it keeps called, so the work in progress goes on with them."""
    if "epoch_start" not in epoch:
        return set(state.get("loaded_plugins", []))
    kept = state["messages"][epoch["epoch_start"] :]
    calls = [call for message in kept if isinstance(message, AIMessage) for call in message.tool_calls]
    return {plugin for call in calls if (plugin := mcp.plugin_of(call["name"]))}


async def _prompt_changed(
    state: AgentState, store: BaseStore, user_id: str, thread_id: str, mcp: McpTools, catalog: dict[str, list[str]]
) -> bool:
    """What the epoch's system prompt or tools were built from changed: the name, the pinned skills,
    the prompt texts the user edits or the plugins' tools."""
    if await is_renamed(state, store) or await is_repinned(state, store, user_id, thread_id):
        return True
    if await is_reworded(state):
        return True
    if state.get("plugin_tools", {}) != catalog:
        return True
    return state.get("mcp_tools", []) != mcp.definitions(state.get("loaded_plugins", []))


def _loaded_node(mcp: McpTools) -> Node:
    """Runs after each round of tool calls. A round that asked for plugins' tools (core/plugin_loading.py)
    loads them, so the next call offers them. When the round offered a plugin and the user installed it, a
    new epoch at the same point brings its tools, so the agent uses them now, not from the user's next
    message. Nothing is split or summarized: the prompt and tools change, the messages stay."""

    async def _loaded(state: AgentState, runtime: Runtime[Context], config: RunnableConfig) -> dict:
        calls = _last_calls(state["messages"])
        thread_id = thread_of(config)
        catalog = loadable(mcp.catalog(), thread_id)
        before = state.get("loaded_plugins", [])
        loaded = sorted({*before, *await plugin_loading.requested(calls, catalog, mcp.plugin_of)})
        definitions = mcp.definitions(loaded)
        installed = _offered_plugin(calls) and (
            state.get("plugin_tools", {}) != catalog or state.get("mcp_tools", []) != definitions
        )
        if loaded == before and not installed:
            return {}
        update: dict[str, Any] = {"loaded_plugins": loaded, "mcp_tools": definitions}
        if installed:
            user_id, store = runtime.context.user_id, require_store(runtime.store)
            update |= await reopen(state, store, user_id, thread_id, datetime.now(UTC), catalog)
            update["plugin_tools"] = catalog
        return update

    return _loaded


def _last_calls(messages: Sequence[Any]) -> list[ToolCall]:
    last = next((m for m in reversed(messages) if isinstance(m, AIMessage)), None)
    return last.tool_calls if last is not None else []


def _offered_plugin(calls: Sequence[ToolCall]) -> bool:
    return any(call["name"] == "offer_plugin" for call in calls)


def each_tool_call(node: str) -> Callable[[MessagesState], str | list[Send]]:
    """Routes each tool call of the last reply to `node` as a task of its own. Subagents started by
    parallel delegate calls then keep their checkpoints apart, so each pauses and resumes for its own
    approvals (core/subagent.py)."""

    def _route(state: MessagesState) -> str | list[Send]:
        last = state["messages"][-1]
        calls = last.tool_calls if isinstance(last, AIMessage) else []
        return [Send(node, [call]) for call in calls] or END

    return _route


def _after_agent(route: Callable[[MessagesState], str | list[Send]]) -> Callable[[AgentState], str | list[Send]]:
    """A call refused as too large goes to be shrunk and made again; any other, its tool calls or the end."""

    def _route(state: AgentState) -> str | list[Send]:
        return "shrink" if state.get("request_too_large") else route(state)

    return _route


def _shrink_node(summarizer: Summarizer, mcp: McpTools) -> Node:
    """Shrinks the conversation after a model call refused as too large (conversation/oversized.py). A new epoch
    keeps the plugins loaded: the run is in the middle of its work."""

    async def _shrink(state: AgentState, runtime: Runtime[Context], config: RunnableConfig) -> dict:
        user_id, store = runtime.context.user_id, require_store(runtime.store)
        thread_id = config.get("configurable", {})["thread_id"]
        catalog = loadable(mcp.catalog(), thread_id)
        update = await shrink(state, store, user_id, thread_id, summarizer, datetime.now(UTC), catalog)
        if "system_prompt" in update:
            loaded = [plugin for plugin in state.get("loaded_plugins", []) if plugin in catalog]
            update |= {"loaded_plugins": loaded, "mcp_tools": mcp.definitions(loaded), "plugin_tools": catalog}
        return {**update, "request_too_large": False, "shrunk_at": len(state["messages"])}

    return _shrink


def asking_for_calls(execute_call: AsyncToolCallWrapper) -> AsyncToolCallWrapper:
    """Wraps a tool node's calls so each approval asked while one runs names it (core/tools/approval.py): the apps
    show the call's own card waiting for the answer."""

    async def _wrap(request: ToolCallRequest, execute: Callable[[ToolCallRequest], Awaitable[Any]]) -> Any:
        with approval.for_call(request.tool_call["id"] or ""):
            return await execute_call(request, execute)

    return _wrap


def mcp_calls(mcp: McpTools) -> AsyncToolCallWrapper:
    """Runs calls to plugins' tools, which the tool node doesn't know: they're looked up when called,
    so a tool that was turned off or whose plugin went away stops working at once."""

    async def _wrap(request: ToolCallRequest, execute: Callable[[ToolCallRequest], Awaitable[Any]]) -> Any:
        if request.tool is not None:
            return await execute(request)
        name = request.tool_call["name"]
        if (tool := mcp.tool(name)) is not None:
            return await execute(request.override(tool=tool))
        if mcp.offered(name):
            return ToolMessage(mcp.unavailable(name), tool_call_id=request.tool_call["id"], name=name, status="error")
        return await execute(request)

    return _wrap


def _agent_node(
    models: Callable[[str], BaseChatModel], tools: Sequence[BaseTool], main: ModelChoice, backups: BackupModels | None
) -> Node:
    """`models`: the model by its id; the conversation's is the one its epoch says (`_epoch_node`). One that fails on
    the provider's side hands the call to the backups, when there are any."""

    async def _agent(state: AgentState, runtime: Runtime[Context], config: RunnableConfig) -> dict:
        kept = trimmed(state["messages"], state.get("epoch_start", 0), state.get("trimmed_before", 0))
        epoch = answered(own_model.without_marks(failed.without_marks(without_routed(without_spoken(kept)))))
        system = SystemMessage(state["system_prompt"])
        store, thread_id = require_store(runtime.store), thread_of(config)
        bound = [*offered(tools, thread_id), *state.get("mcp_tools", [])]

        async def _call(llm: BaseChatModel, provider: str) -> BaseMessage:
            messages = await asyncio.to_thread(
                hydrate, epoch, provider in IMAGES_IN_TOOL_RESULTS, pdfs=provider not in WITHOUT_PDFS
            )

            async def _ask(model: BaseChatModel) -> BaseMessage:
                return await model.bind_tools(bound).ainvoke([system, *messages])

            return await whole_reply(_ask, llm, store, thread_id)

        model = state.get("model", "") or main.model
        answered_by = ""
        try:
            response = await _call(models(model), main.provider)
        except Exception as e:
            try:
                if backups is None or not provider_failed(e):
                    raise
                noted = state.get("answered_by", "")
                response, answered_by = await reply_with_backups(backups, store, model, e, _call, noted)
                response = led_by(e.shown if isinstance(e, StreamBrokenError) else "", response)
            except Exception as last:
                if not isinstance(last, StreamBrokenError) or not last.shown:
                    return _refused(state, last)
                response = await dropped_reply(last.shown, store)
        if isinstance(response, AIMessage):
            # Never "write to me in an hour": a check is scheduled instead (core/conversation/checks.py).
            response = await checks.instead_of_coming_back(
                store, runtime.context, thread_id, state["messages"], response
            )
        return _replied(state, response, answered_by)

    return _agent


def _replied(state: AgentState, response: BaseMessage, answered_by: str) -> dict:
    now = datetime.now(UTC)
    if isinstance(response, AIMessage):
        called_at.stamp(response, now)
    return {
        "messages": [response],
        "usage_anchor": usage_anchor(response, len(state["messages"]) + 1),
        "last_model_call": now.isoformat(),
        "answered_by": answered_by,
    }


def _refused(state: AgentState, error: Exception) -> dict:
    """A call refused as too large asks for the conversation to be shrunk, once; any other error stops the run."""
    if not too_large(error):
        raise error
    if shrunk_already(state):
        raise ConversationTooLargeError() from error
    return {"request_too_large": True}
