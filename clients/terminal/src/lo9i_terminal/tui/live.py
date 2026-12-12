"""Reacts to daemon events while the app is open: memory and skills reload the pages that show them, finished jobs and
background work, MCP servers or skills that keep failing, MCP servers whose sign-in stopped working, a plugin's
sign-in its check refused and new plugin updates show a notification, changes refresh an open screen that shows them
(its `RELOADS_ON`, in the background), a rename updates the title, a new language is used for what shows after it,
pinning or unpinning a skill, changing the conversation's model (with the note it leaves), titling the conversation
and background subagents update the subtitle (one waiting for the user says so), runs started elsewhere in this
conversation appear in the chat live, a message written in the inbox while an update installed goes where the daemon
sent it on after it, and a conversation left with /clear while its reply was running reports when it finishes."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol


class LiveApp(Protocol):
    def reload_screen(self, kind: str) -> None: ...
    def refresh_title(self) -> Awaitable[None]: ...
    def refresh_language(self) -> Awaitable[None]: ...
    def refresh_thread(self) -> Awaitable[None]: ...
    def model_changed(self, changed: dict[str, Any]) -> None: ...
    def refresh_agents(self) -> Awaitable[None]: ...
    def refresh_plugin_updates(self) -> Awaitable[None]: ...
    def mirror_run(self, run: dict[str, Any]) -> None: ...
    def go_where_sent(self, sent: dict[str, Any]) -> Awaitable[None]: ...
    def show_job(self, job: dict[str, Any]) -> None: ...
    def show_background_ended(self, ended: dict[str, Any]) -> None: ...
    def show_subagent(self, subagent: dict[str, Any]) -> Awaitable[None]: ...
    def show_failing(self, failing: dict[str, Any]) -> None: ...
    def show_signed_out(self, signed_out: dict[str, Any]) -> None: ...
    def show_sign_in_refused(self, refused: dict[str, Any]) -> Awaitable[None]: ...

    def show_ending(self, ending: dict[str, Any]) -> None: ...
    def run_finished(self, run: dict[str, Any]) -> None: ...
    def refresh_context(self) -> Awaitable[None]: ...
    def reload_host(self) -> Awaitable[None]: ...


def handlers(app: LiveApp) -> dict[str, Callable[[dict[str, Any]], Awaitable[None] | None]]:
    def memory(_: dict[str, Any]) -> None:
        """About you (/profile)."""
        app.reload_screen("memory")

    def skills(_: dict[str, Any]) -> None:
        """/skills and /plugins."""
        app.reload_screen("skills")

    def screen(kind: str) -> Callable[[dict[str, Any]], None]:
        return lambda _: app.reload_screen(kind)

    async def settings(_: dict[str, Any]) -> None:
        await app.refresh_language()
        await app.refresh_title()
        await app.refresh_plugin_updates()
        app.reload_screen("settings")

    async def plugins(_: dict[str, Any]) -> None:
        """A check of the repositories found something new: the title's updates and the Plugins list."""
        await app.refresh_plugin_updates()
        app.reload_screen("plugins")

    async def thread(_: dict[str, Any]) -> None:
        """The conversation's pinned skills or the agent it's handed to changed."""
        await app.refresh_thread()

    def tasks(kind: str) -> Callable[[dict[str, Any]], Awaitable[None]]:
        async def changed(_: dict[str, Any]) -> None:
            """A coding task's progress or end: the subtitle's line, and the open conversations."""
            await app.refresh_thread()
            app.reload_screen(kind)

        return changed

    async def conversations(_: dict[str, Any]) -> None:
        """A conversation was listed, titled or deleted: the subtitle's title, and /conversations."""
        await app.refresh_thread()
        app.reload_screen("conversations")

    async def conversation_model(data: dict[str, Any]) -> None:
        """A conversation's model changed: the note it left, and the subtitle."""
        app.model_changed(data)
        await app.refresh_thread()

    async def ending(data: dict[str, Any]) -> None:
        """A restart or stop asked for or taken back: said, and shown in /host."""
        app.show_ending(data)
        await app.reload_host()

    def run(data: dict[str, Any]) -> None:
        """A reply started: shown live when it's in this conversation, and in the open conversations."""
        app.mirror_run(data)
        app.reload_screen("run")

    async def run_finished(data: dict[str, Any]) -> None:
        """A reply ended: what /host waits for, how full the conversation's context is now, and the open
        conversations."""
        app.run_finished(data)
        app.reload_screen("run_finished")
        await app.refresh_context()
        await app.reload_host()

    async def agent_context(_: dict[str, Any]) -> None:
        """The agent a conversation is handed to said how full its context is now, while it works."""
        await app.refresh_context()

    async def subagents(data: dict[str, Any]) -> None:
        """A background subagent started, changed status or ended: the line under the title, /subagents."""
        await app.show_subagent(data)
        app.reload_screen("subagents")

    async def mcp(_: dict[str, Any]) -> None:
        """Plugins changed: an agent's command may have come or gone."""
        await app.refresh_agents()
        app.reload_screen("mcp")

    return {
        "memory": memory,
        "skills": skills,
        "integrations": screen("integrations"),
        "channels": screen("channels"),
        "clients": screen("clients"),
        "jobs": screen("jobs"),
        "conversations": conversations,
        "notifications": screen("notifications"),
        # Files deleted from the Files list: /files.
        "files": screen("files"),
        "home": screen("home"),
        "doctor": screen("doctor"),
        "proactive": screen("proactive"),
        "prompts": screen("prompts"),
        "devices": screen("devices"),
        "mcp": mcp,
        "settings": settings,
        "plugins": plugins,
        "pinned_skills": thread,
        "handoffs": thread,
        "conversation_model": conversation_model,
        "agent_task_progress": tasks("agent_task_progress"),
        "agent_task_reports": tasks("agent_task_reports"),
        "agent_context": agent_context,
        # The agent a conversation is handed to is done with the job: /folder reads its folder again.
        "agent_finished": screen("agent_finished"),
        "job": app.show_job,
        "background_ended": app.show_background_ended,
        "subagents": subagents,
        # One took a step: /subagents shows what it's doing.
        "subagent_step": screen("subagent_step"),
        # A conversation's coding agents' sessions changed: /subagents lists them with the subagents.
        "tasks_beside": screen("tasks_beside"),
        "failing": app.show_failing,
        "signed_out": app.show_signed_out,
        "sign_in_refused": app.show_sign_in_refused,
        "update": screen("update"),
        "ending": ending,
        "run": run,
        "run_finished": run_finished,
        "sent_on": app.go_where_sent,
    }
