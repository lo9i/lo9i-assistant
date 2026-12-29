"""Plain line-by-line REPL, used when input or output isn't a terminal (pipes, scripts)."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime

from lo9i.client import DaemonClient, DaemonUnavailableError
from lo9i.client.files import load_attachment
from lo9i.core.agent import (
    Agent,
    ConversationError,
    HandoffError,
    Importable,
    InvalidNameError,
    LanguageError,
    ModelChangeError,
    SandboxUnavailableError,
    Session,
    SkillError,
    TaskSession,
)
from lo9i.core.anonymous import is_anonymous
from lo9i.core.attachments import Attachment
from lo9i.core.config import settings
from lo9i.core.events import (
    ApprovalRequired,
    Dispatched,
    Event,
    is_form,
    is_plugin_offer,
    is_plugin_setup,
    is_question,
)
from lo9i.core.usage.limits import SpendingLimitsError
from lo9i_terminal import i18n
from lo9i_terminal.approval_text import approval_title, approval_why, summary_lines
from lo9i_terminal.channels_text import describe as describe_channel
from lo9i_terminal.commands import GET_TO_KNOW_ME, agent_commands, help_lines
from lo9i_terminal.conversations_text import listed, listed_title, when
from lo9i_terminal.folder_prompt import FolderPrompt
from lo9i_terminal.i18n import t
from lo9i_terminal.jobs_text import summary as jobs_summary
from lo9i_terminal.limits_text import LIMITS, NotAnAmountError, amount_of
from lo9i_terminal.limits_text import describe as describe_limits
from lo9i_terminal.logs_text import log_line
from lo9i_terminal.mcp_text import shown as shown_servers
from lo9i_terminal.mcp_text import summary as mcp_summary
from lo9i_terminal.models_text import model_lines
from lo9i_terminal.notifications_text import notification_line
from lo9i_terminal.plugins_text import checked_line, from_repositories, last_checked, source
from lo9i_terminal.profile_text import section_label
from lo9i_terminal.render import render
from lo9i_terminal.sandbox_text import describe as describe_sandbox
from lo9i_terminal.sessions_text import describe as describe_sessions
from lo9i_terminal.skill_imports_text import detail, label, numbers, outcome, selectable, suggestions
from lo9i_terminal.style import GREEN, RESET, YELLOW, code, paint
from lo9i_terminal.subagents_text import (
    Listed,
    conversation_titles,
    listed_line,
    newest_first,
    subagent_detail,
    task_session_detail,
)
from lo9i_terminal.usage_text import describe as describe_usage
from lo9i_terminal.usage_text import start_of_today
from lo9i_terminal.web_search_text import describe as describe_web_search

_USER_PROMPT = f"\n{paint(GREEN, '> ')}{code(GREEN)}"


class Repl:
    def __init__(self, service: DaemonClient, session: Session):
        self._service = service
        self._session = session
        # The REPL starts on the inbox (main.py); a message there goes where it belongs.
        self._inbox_id = session.thread_id
        self._attachments: list[Attachment] = []
        self._commands: dict[str, Callable[[str], Awaitable[None]]] = {
            "/help": self._help,
            "/clear": self._clear,
            "/anon": self._anon,
            "/inbox": self._inbox,
            "/move": self._move,
            "/conversations": self._conversations,
            "/notifications": self._notifications,
            "/subagents": self._subagents,
            "/attach": self._attach,
            "/mcp": self._mcp,
            "/startup": self._startup,
            "/host": self._host,
            "/model": self._model,
            "/audio": self._audio,
            "/websearch": self._web_search,
            "/sandbox": self._sandbox,
            "/skills": self._skills,
            "/import-skills": self._import_skills,
            "/plugins": self._plugins,
            "/name": self._name,
            "/language": self._language,
            "/pin": self._pin,
            "/unpin": self._unpin,
            "/use": self._use,
            "/get-to-know-me": self._get_to_know_me,
            "/about-you": self._about_you,
            "/jobs": self._jobs,
            "/usage": self._usage,
            "/limits": self._limits,
            "/logs": self._logs,
            "/profile": self._profile,
            "/sessions": self._sessions,
            "/": self._help,
        }

    async def loop(self) -> None:
        await self._conversations("")
        print(t("A message goes on in the conversation it's about, or starts one. /help for commands."))
        while (line := await _read_line(_USER_PROMPT)) is not None and line != "/quit":
            if line or self._attachments:
                await self._handle(line)

    async def _handle(self, line: str) -> None:
        name, _, arg = line.partition(" ")
        command = self._commands.get(name)
        if command:
            await command(arg.strip())
        elif agent := await self._agent(name):
            await self._hand(agent, arg.strip())
        else:
            await self._chat(line)

    async def _agent(self, name: str) -> Agent | None:
        """The installed plugin's agent this command switches to, like /claude."""
        if not name.startswith("/"):
            return None
        agents = await self._service.conversations.agents()
        offered = {c.name for c in agent_commands(agents)}
        return next((a for a in agents if f"/{a.command}" == name and name in offered), None)

    async def _hand(self, agent: Agent, arg: str) -> None:
        """`/claude <folder>` hands the conversation to the agent, `/claude off` back; alone it picks the folder."""
        if arg == "off":
            await self._service.conversations.take_back(self._session.thread_id)
            print(t("The assistant answers again from your next message."))
            return
        folder = arg or await FolderPrompt(self._service.conversations, _read_line).pick(agent.name)
        if not folder:
            return
        if self._session.thread_id == self._inbox_id:
            await self._clear("")  # the inbox sends every message on, so the agent gets a new conversation
        try:
            handoff = await self._service.conversations.hand_to(self._session.thread_id, agent.command, folder)
        except HandoffError as e:
            print(e)
            return
        print(
            t("{agent} answers from your next message, working in {folder}.", agent=handoff.name, folder=handoff.folder)
        )

    async def _chat(self, text: str) -> None:
        attachments, self._attachments = self._attachments, []
        try:
            await self._run_turn(text, attachments)
        except DaemonUnavailableError as e:
            print(e)

    async def _run_turn(self, text: str, attachments: list[Attachment]) -> None:
        await self._turn(self._service.send(self._session, text, attachments))

    async def _turn(self, events: AsyncIterator[Event]) -> None:
        """Shows the run, then goes where the inbox sent its message on."""
        shown = await render(events)
        dispatched = shown.dispatched
        while shown.approvals:
            decisions = await _collect_decisions(shown.approvals)
            shown = await render(self._service.resume(self._session, decisions))
            dispatched = dispatched or shown.dispatched
        if dispatched is not None:
            await self._go_on(dispatched)

    async def _go_on(self, dispatched: Dispatched) -> None:
        """The inbox sent the message on: to the conversation it went to, or a new one, where it's sent. The
        next message goes there too; /inbox goes back."""
        if dispatched.thread_id:
            await self._service.resume_thread(self._session.user_id, dispatched.thread_id)
            self._session.thread_id = dispatched.thread_id
        else:
            self._session.thread_id = await self._service.new_thread(self._session.user_id)
        print(t("In {title}. /inbox goes back.", title=dispatched.title))
        if dispatched.carried:
            print(t("From the inbox:") + f"\n{dispatched.carried}")
        if dispatched.brief:
            print(t("Task for {agent}:", agent=dispatched.brief) + f"\n{dispatched.text}")
        shown = (dispatched.text, dispatched.brief, dispatched.carried)
        await self._turn(self._service.send_dispatched(self._session, dispatched.id, *shown))

    async def _get_to_know_me(self, _: str) -> None:
        """In a conversation of its own."""
        await self._clear("")
        await self._chat(GET_TO_KNOW_ME)

    async def _help(self, _: str) -> None:
        extra = agent_commands(await self._service.conversations.agents())
        print(t("Commands:") + "\n" + "\n".join(f"  {line}" for line in help_lines(extra)))

    async def _clear(self, _: str) -> None:
        left = self._session.thread_id
        self._session.thread_id = await self._service.new_thread(self._session.user_id)
        await self._end_if_anonymous(left)
        print(t("New conversation {id}. /inbox goes back.", id=self._session.thread_id))

    async def _anon(self, _: str) -> None:
        """A new anonymous conversation: nothing in it is remembered."""
        left = self._session.thread_id
        self._session.thread_id = await self._service.new_thread(self._session.user_id, anonymous=True)
        await self._end_if_anonymous(left)
        print(
            t(
                "Anonymous conversation: nothing in it is remembered. /clear or /inbox deletes it, and so do "
                "{minutes} minutes without activity.",
                minutes=settings.anonymous_idle_minutes,
            )
        )

    async def _end_if_anonymous(self, left: str) -> None:
        """There's no list of open conversations here to go back to it from: leaving an anonymous one closes it."""
        if is_anonymous(left):
            await self._service.conversations.close(left)

    async def _inbox(self, _: str) -> None:
        left = self._session.thread_id
        self._session.thread_id = self._inbox_id = await self._service.inbox_thread(self._session.user_id)
        await self._end_if_anonymous(left)
        print(t("In the inbox: the next message goes on where it belongs."))

    async def _move(self, _: str) -> None:
        """Asks in the inbox where the last message it sent on goes instead, and goes there."""
        await self._inbox("")
        await self._turn(self._service.move_dispatched(self._session))

    async def _notifications(self, arg: str) -> None:
        """/notifications lists them, numbered, newest first; /notifications <number> opens its conversation."""
        items = await self._service.notifications.list()
        if not arg.isdigit():
            print("\n".join(f"{i}. {notification_line(n)}" for i, n in enumerate(items, 1)) or t("No notifications."))
            await self._service.notifications.mark_read()
            return
        index = int(arg) - 1
        if not 0 <= index < len(items) or not items[index].thread_id:
            print(t("No conversation to open for that number."))
            return
        await self._open(items[index].thread_id, items[index].title)

    async def _subagents(self, arg: str) -> None:
        """/subagents lists this conversation's background subagents and coding agents' sessions, numbered, newest
        first; /subagents all every conversation's, each after its conversation; a number after either shows one's
        steps and answer. Answering what one waits for needs the full app."""
        words = arg.split()
        everywhere = bool(words) and words[0].lower() == "all"
        number = words[everywhere] if len(words) > everywhere else ""
        items = await self._background_work(everywhere)
        if not number.isdigit():
            print(await self._subagent_lines(items, everywhere) or t("No subagents here."))
            return
        index = int(number) - 1
        if not 0 <= index < len(items):
            print(t("No subagent with that number."))
            return
        print(await self._detail(items[index]))

    async def _background_work(self, everywhere: bool) -> list[Listed]:
        if everywhere:
            return newest_first(await self._service.subagents.list(), await self._service.tasks.everywhere())
        thread_id = self._session.thread_id
        subagents = await self._service.subagents.list(thread_id)
        return newest_first(subagents, await self._service.tasks.sessions(thread_id))

    async def _detail(self, listed: Listed) -> str:
        if isinstance(listed, TaskSession):
            return task_session_detail(await self._service.tasks.session(listed.thread_id, listed.id))
        details = await self._service.subagents.get(listed.id)
        return subagent_detail(details.subagent, details.steps)

    async def _subagent_lines(self, items: list[Listed], everywhere: bool) -> str:
        titles = conversation_titles(items, await self._service.conversations.recent()) if everywhere else {}
        lines = (listed_line(s, conversation=titles.get(s.thread_id, "")) for s in items)
        return "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))

    async def _open(self, thread_id: str, title: str) -> None:
        await self._service.resume_thread(self._session.user_id, thread_id)
        self._session.thread_id = thread_id
        print(t("Opened: {title}", title=title))

    async def _conversations(self, arg: str) -> None:
        """/conversations lists them, numbered, newest first; /conversations <number> opens one."""
        items = listed(await self._service.conversations.recent())
        if not arg.isdigit():
            lines = [f"{i}. {listed_title(c)} ({when(c)})" for i, c in enumerate(items, 1)]
            print("\n".join(lines) or t("No conversations yet."))
            return
        index = int(arg) - 1
        if not 0 <= index < len(items):
            print(t("No conversation with that number."))
            return
        await self._open(items[index].thread_id, listed_title(items[index]))

    async def _plugins(self, _: str) -> None:
        """Lists them, the installed channels' setup and the email accounts; installing, pressing a
        channel's buttons and connecting an account need the full app (they ask for values)."""
        read = await self._service.repositories.plugins(cached=True)
        found, unread = from_repositories(read)
        if checked := last_checked(read):
            print(t("As the repositories offered them when last checked ({checked}).", checked=_checked(checked)))
        print(
            "\n".join(
                f"{p.name} ({source(p)}): {t('installed') if p.installed else t('not installed')}. {p.description}"
                for p in found
            )
        )
        print("\n".join(unread))
        channels = await self._service.channels.list()
        if channels:
            print("\n\n".join(describe_channel(c) for c in channels))
        await self._email()

    async def _skills(self, _: str) -> None:
        skills = await self._service.skills.list()
        print("\n".join(f"{s.name}: {s.description}" for s in skills) or t("No skills yet."))

    async def _import_skills(self, arg: str) -> None:
        """/import-skills lists Claude Code's and Codex's skills, numbered; /import-skills <numbers> imports those (like
        1 3 5-7), and `replace` in it replaces a skill of yours with the same name instead of adding the agent's."""
        found = await self._service.skills.importable()
        if not arg:
            print(_importable_list(found.skills) or detail(None))
            print(suggestions(found.suggestions))
            return
        picked = [found.skills[n - 1] for n in numbers(arg, len(found.skills))]
        ids = [i.id for i in picked if selectable(i)]
        if not ids:
            print(t("Pick the skills to import first."))
            return
        outcomes = await self._service.skills.import_skills(ids, "replace" in arg.split())
        print("\n".join(outcome(o) for o in outcomes))

    async def _name(self, arg: str) -> None:
        if not arg:
            print(await self._service.identity.name() or t("The assistant has no name yet: /name <name>."))
            return
        try:
            print(t("Renamed to {name}.", name=await self._service.identity.rename(arg)))
        except InvalidNameError as e:
            print(e)

    async def _language(self, arg: str) -> None:
        """/language says the one in use and the choices; /language es sets it, for every app."""
        if not arg:
            chosen = await self._service.language.get()
            print(t("The apps' language is {language}. Choose auto, en or es: /language es.", language=chosen))
            return
        try:
            i18n.use(await self._service.language.set(arg))
        except LanguageError as e:
            print(e)
            return
        print(t("Language set to {language}.", language=arg))

    async def _pin(self, arg: str) -> None:
        thread_id = self._session.thread_id
        if not arg:
            pinned = await self._service.conversations.pinned(thread_id)
            print(t("Pinned: {skills}.", skills=", ".join(pinned)) if pinned else t("No skills pinned: /pin <skill>."))
            return
        try:
            await self._service.conversations.pin(thread_id, arg)
        except SkillError as e:
            print(e)
            return
        print(t("Pinned {skill} to this conversation, from your next message.", skill=arg))

    async def _unpin(self, arg: str) -> None:
        if not arg:
            print(t("Which skill? /unpin <skill>."))
            return
        await self._service.conversations.unpin(self._session.thread_id, arg)
        print(t("Unpinned {skill}, from your next message.", skill=arg))

    async def _use(self, arg: str) -> None:
        """/use lists the models this conversation can answer with, numbered, the one it answers with marked; /use
        <number>, <model> or main changes it from the next message."""
        try:
            offered = await self._service.conversations.models()
        except ModelChangeError as e:
            print(e)
            return
        lines = model_lines(offered, await self._service.conversations.model(self._session.thread_id))
        if not arg:
            print("\n".join(f"{i}. {line.strip()}" for i, line in enumerate(lines, 1)))
            return
        ids = list(lines.values())
        model = ids[int(arg) - 1] if arg.isdigit() and 0 < int(arg) <= len(ids) else "" if arg == "main" else arg
        try:
            changed = await self._service.conversations.set_model(self._session.thread_id, model)
        except (ModelChangeError, ConversationError) as e:
            print(e)
            return
        print(t("This conversation answers with {model} from your next message.", model=changed.name))

    async def _jobs(self, _: str) -> None:
        jobs = await self._service.jobs.list()
        print("\n".join(f"{j.label}: {jobs_summary(j)}" for j in jobs) or t("No scheduled jobs."))

    async def _usage(self, arg: str) -> None:
        """/usage [days|today]"""
        today = arg.strip().lower() in ("today", t("Today").lower())
        since = start_of_today() if today else None
        days = 1 if today else int(arg) if arg.isdigit() else 7
        usage = self._service.usage
        print(describe_usage(await usage.report(days, since), await usage.tokens(days, since), today=today))

    async def _limits(self, arg: str) -> None:
        """/limits shows the spending limits; /limits <job-run|job-day|conversation|day> <amount|off> sets one."""
        name, _, typed = arg.partition(" ")
        kind = next((k for k, (word, _) in LIMITS.items() if word == name), None)
        status = await self._service.usage.spending()
        if kind is None:
            print(describe_limits(status) + "\n\n" + t("Set one: /limits day 5, or /limits day off."))
            return
        try:
            changed = replace(status.limits, **{kind: amount_of(typed)})
            print(describe_limits(await self._service.usage.set_limits(changed)))
        except (NotAnAmountError, SpendingLimitsError) as e:
            print(e)

    async def _logs(self, arg: str) -> None:
        """The latest entries of the daemon's log; following it needs the full app or the web app."""
        page = await self._service.logs.page("daemon", lines=int(arg) if arg.isdigit() else 50)
        print("\n".join(log_line(e) for e in page.entries) or t("Nothing logged yet."))

    async def _about_you(self, _: str) -> None:
        """Answered in the full app or the web app, as the profile is edited."""
        print(t("Answer it with /about-you in the full-screen app, or in the web app's Settings → About you."))

    async def _profile(self, _: str) -> None:
        """Shows it; editing needs the full app or the web app."""
        profile = (await self._service.memory.snapshot()).profile
        lines = [f"{section_label(name)}: {'; '.join(items)}" for name, items in profile.items()]
        print("\n".join(lines) or t("The profile is empty."))

    async def _sessions(self, _: str) -> None:
        print(describe_sessions(await self._service.clients.list(), self._service.clients.own_id))

    async def _audio(self, _: str) -> None:
        status = await self._service.speech.settings()
        languages = ", ".join(status.languages)
        print(
            t(
                "Voice messages: {model}, {decoding}, languages {languages}.",
                model=status.model,
                decoding=status.decoding,
                languages=languages,
            )
        )
        print(t("Spoken replies: {mode}, voice {voice}.", mode=status.spoken_replies, voice=status.voice))
        print(t("Change them with /audio in the full-screen app."))

    async def _model(self, _: str) -> None:
        status = await self._service.model.status()
        source = t("set in the app") if status.source == "app" else t("from .env")
        print(
            t(
                "Model: {provider} ({source}), main {model}, worker {worker}.",
                provider=status.provider,
                source=source,
                model=status.model,
                worker=status.worker_model,
            )
        )
        print(t("Change it in the full-screen app with /model."))

    async def _startup(self, _: str) -> None:
        status = await self._service.system.startup_status()
        print(
            t("Start at boot is on. Change it in the full-screen app with /startup.")
            if status.enabled
            else t("Start at boot is off. Change it in the full-screen app with /startup.")
        )

    async def _host(self, _: str) -> None:
        host = await self._service.system.host()
        print(
            f"{host.hostname}: {host.os} {host.arch}, lo9i v{host.version}. "
            + t("More in the full-screen app with /host.")
        )

    async def _email(self) -> None:
        accounts = await self._service.email.accounts()
        if not accounts:
            print(t("No email account is connected. Set one up in the full-screen app, in /plugins."))
        for account in accounts:
            default = t(" (default)") if account.default else ""
            server = f"{account.host}:{account.port}"
            print(
                t(
                    "Email: {account} <{address}>{default} via {server}",
                    account=account.label,
                    address=account.sender,
                    default=default,
                    server=server,
                )
            )
        if accounts:
            allowed = ", ".join([t("your accounts"), *await self._service.email.recipients()])
            print(t("Sends without asking to: {allowed}", allowed=allowed))

    async def _mcp(self, _: str) -> None:
        servers = shown_servers(await self._service.mcp.servers())
        for server in servers:
            print(mcp_summary(server))
        print(
            t("Manage them in the full-screen app with /mcp.")
            if servers
            else t("No MCP servers. Add them in the full-screen app with /mcp.")
        )

    async def _web_search(self, _: str) -> None:
        """Status only: the key is set in the full-screen app, so it never lands in the input history."""
        status = await self._service.web_search.status()
        text = describe_web_search(status, "")
        print(
            text.replace(t("Paste it below."), t("Set it in the full-screen app with /websearch."))
            if not status.brave_key_set
            else text
        )

    async def _sandbox(self, arg: str) -> None:
        """/sandbox shows it, /sandbox on or off changes it."""
        sandbox, error = self._service.sandbox, ""
        try:
            status = await sandbox.set_enabled(arg == "on") if arg in ("on", "off") else await sandbox.status()
        except SandboxUnavailableError as e:
            status, error = await sandbox.status(), str(e)
        print(describe_sandbox(status, error))

    async def _attach(self, arg: str) -> None:
        try:
            attachment = load_attachment(arg)
        except FileNotFoundError as e:
            print(e)
            return
        self._attachments.append(attachment)
        print(t("Attached {name} ({type}).", name=attachment.name, type=attachment.media_type))


def _importable_list(items: list[Importable]) -> str:
    lines = [f"{n}. {label(i)}\n   {detail(i).replace(chr(10), chr(10) + '   ')}" for n, i in enumerate(items, 1)]
    if lines:
        lines.append(t("/import-skills <numbers> imports them (like 1 3 5-7); add replace to replace yours."))
    return "\n".join(lines)


async def _read_line(prompt: str) -> str | None:
    try:
        return (await asyncio.to_thread(input, prompt)).strip()
    except (EOFError, KeyboardInterrupt):
        return None
    finally:
        print(code(RESET), end="", flush=True)


async def _collect_decisions(approvals: list[ApprovalRequired]) -> dict[str, dict]:
    decisions = {}
    for approval in approvals:
        request = approval.request
        if is_question(request):
            decisions[approval.interrupt_id] = await _answer_question(request)
            continue
        if is_form(request):
            decisions[approval.interrupt_id] = await _answer_form(request)
            continue
        if is_plugin_setup(request):
            print(paint(YELLOW, "\n" + t("Set up {name} in /plugins in the full app.", name=request.get("name"))))
            decisions[approval.interrupt_id] = {"done": True}
            continue
        if is_plugin_offer(request):
            # Tokens are typed only in the install dialog, which the full app has.
            offer = t(
                "The assistant offers {name}. Install it with /plugins in the full app.", name=request.get("name")
            )
            print(paint(YELLOW, f"\n{offer}"))
            decisions[approval.interrupt_id] = {"installed": False}
            continue
        print(paint(YELLOW, f"\n{_asked(request)}"))
        answer = await _read_line(t("[y/N or reason to reject] ")) or ""
        approved = answer.lower() in ("y", "yes", t("y"), t("yes"))
        decisions[approval.interrupt_id] = {"approved": approved, "reason": None if approved else answer}
    return decisions


def _asked(request: dict) -> str:
    """The call in plain words (approval_text.py); a request without them in a line, with its command."""
    if not (lines := summary_lines(request)):
        asked = t("Approve {tool} ({reason}):", tool=request.get("tool"), reason=request.get("reason"))
        return f"{asked} {request.get('command')}"
    return "\n".join([f"{approval_title(request)} {approval_why(request)}".rstrip(), *lines])


async def _answer_form(request: dict) -> dict:
    """A server's form, a field a line (empty leaves it out), or its link; `n` alone declines it."""
    print(paint(YELLOW, "\n" + t("{server} asks:", server=request.get("asked_by")) + f" {request.get('message')}"))
    if url := request.get("url"):
        print(url)
        answer = await _read_line(t("[y when you opened it, N to decline] ")) or ""
        return {"action": "accept" if answer.lower() in ("y", "yes", t("y"), t("yes")) else "decline"}
    content: dict[str, object] = {}
    for field in request.get("fields") or []:
        given = await _read_line(_field_prompt(field))
        if given is None or given.strip().lower() == "n":
            return {"action": "decline"}
        if given.strip():
            content[field["key"]] = _field_value(field, given.strip())
    return {"action": "accept", "content": content}


def _field_prompt(field: dict) -> str:
    options = field.get("options") or []
    listed = "".join(f"\n  {i}. {o['label']}" for i, o in enumerate(options, 1))
    required = " *" if field.get("required") else ""
    hint = t(" (numbers)") if field["type"] == "choices" else t(" (y/n)") if field["type"] == "boolean" else ""
    return f"{field.get('title') or field['key']}{required}{hint}{listed}\n> "


def _field_value(field: dict, given: str) -> object:
    """What the server's form gets for the line typed: the options picked by number, or the text."""
    options = [o["value"] for o in field.get("options") or []]
    picked = [options[int(n) - 1] for n in given.split() if n.isdigit() and 0 < int(n) <= len(options)]
    if field["type"] == "choices":
        return picked
    if field["type"] == "choice":
        return picked[0] if picked else given
    if field["type"] == "boolean":
        return given.lower() in ("y", "yes", t("y"), t("yes"))
    return given


async def _answer_question(request: dict) -> dict:
    """Numbers of the options picked, separated by spaces; nothing skips."""
    options = list(request.get("options", []))
    print(paint(YELLOW, f"\n{request.get('question')}"))
    for number, option in enumerate(options, 1):
        print(f"  {number}. {option}")
    hint = (
        t("[numbers, separated by spaces, or Enter to skip] ")
        if request.get("multiple")
        else t("[a number, or Enter to skip] ")
    )
    answer = await _read_line(hint) or ""
    numbers = {int(n) for n in answer.split() if n.isdigit()}
    picked = [o for i, o in enumerate(options, 1) if i in numbers]
    return {"choices": (picked if request.get("multiple") else picked[:1]) if answer else None}


def _checked(checked: str) -> str:
    return checked_line(checked, checking=False, failed=False, now=datetime.now(UTC)).lower()
