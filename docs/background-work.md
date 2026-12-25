# Background work

Some work goes on after the call that started it returned: a coding agent's task (`start_task`,
docs/agent-plugins.md), or work an MCP server does after its tool answered (a conversion, a download, a
build). When it ends, the daemon tells the conversation that started it (`core/background.py`):

- The assistant: a note in the turn header of the user's next message in that conversation
  (`core/conversation/ended.py`), once. A scheduled job's conversation gets none: nothing is written there
  again.
- When the work failed, or its end asks for it (`follow_up`, below), the assistant doesn't wait for the
  user: a follow-up is queued in that conversation (`core/conversation/queued.py`), and the daemon runs it
  once nothing else runs there (`daemon/queued.py`). Its message has no text of the user's, only the note
  and a line saying why it's there (`prompts/background_follow_up.md`); the apps show it as the notice
  the user got, not as their message (`core/agent/follow_ups.py`). Nothing runs in a conversation handed
  to an agent, or waiting for the user's answer, or once the assistant read the end itself: the note then
  waits for the user's next message.
- The user: it's offered to the notifications feed, which leaves it out, keeping only what needs the user
  (`core/notifications.py`); every app shows a toast (the `background_ended` event: `thread_id`, `channel`, `ok`,
  `text`), which in the web app opens that conversation; and when the work was started from a chat channel
  (Telegram, Slack), the channel gets the same text as a message, kept with that conversation, so replying
  to it goes on there (`core/channels/chat/threads.py`). Scheduled jobs' results are left out the same way. A
  channel now on another conversation also hears of it in the turn header of the user's next message on
  it, as with `send_message`. The follow-up the assistant runs then shows in that channel's chat too, as the
  apps show it (`daemon/channel_runs.py::ChannelMirrors`).

## Coding agents' tasks

A task started with `start_task` is recorded with the conversation it was started in
(`core/agent_tasks/reports.py`, in the Store). The daemon follows every such task until it ends
(`core/agent_tasks/ends.py`), across restarts, and tells its end: done, failed or stopped, with the start
of its result, and the assistant follows it up at once (`follow_up`), saying what came of it. When the
assistant reads the end itself first (`task_status` on an ended task, or `stop_task`), nothing is told, and a
note already waiting in that conversation is dropped. The end isn't told while `task_status` is reading the
task, so a `task_status` that waits for the end gets it alone.

In a conversation the task shows beside it too (`core/agent_tasks/beside.py`): the web app shows the
agent's work live in a tab beside the chat, and the user writes to the agent from there, which can start the session's next task. The
tasks the user starts there, and a task the user stops there, aren't told: they watched them. While tasks run,
the turn header of each user message in the conversation lists them with their latest step. In the inbox,
`start_task` moves the task to a new conversation handed to the agent instead.

A conversation handed to an agent (`/claude`) runs its messages as tasks too; their replies come back in
the conversation, so their ends aren't told.

## Background subagents

`delegate(task, background=True)` sends a subagent off to work while the conversation goes on
(`core/background_subagents/`). Its end is told like a task's, with its whole answer in the assistant's note, and
the assistant always follows it up at once (the follow-up above), so the answer is used while the user may be away.
One the user stopped is only noted for the assistant. What it waits for the user's answer to pauses only it: the
apps answer it on its card, and the chat channel its conversation is on gets it with buttons.

## MCP servers

lo9i advertises the client extension `lo9i/background` in its capabilities. Every call the assistant makes
carries the conversation it's made in, in the request's `_meta`:

```json
{"_meta": {"lo9i/origin": {"user_id": "owner", "thread_id": "…", "channel": "telegram"}}}
```

Treat it as opaque: keep it with the work the call starts, and send it back as it came. A server tells lo9i
about its work with two notifications on its connection, outside the call (the call has returned by
then):

| Method | Params | What |
|---|---|---|
| `notifications/lo9i/work_started` | `work`, `origin`, `title` | Optional. Work named `work` (unique among the server's work in progress, at most 200 characters) is in progress. With `origin` (the call's `lo9i/origin`), the apps list it in that conversation, below; `title` says what it is, for the user. Sent again with the same `work` and `origin`, it gives the title once the server knows it. |
| `notifications/lo9i/work_finished` | `work`, `origin`, `ok`, `text`, `follow_up` | It ended. `origin` is the call's `lo9i/origin`; `ok` is `false` when it failed (default `true`); `text` says what came of it, or what went wrong; `follow_up` (default `false`) asks the assistant to tell the user about it at once, as it does when the work failed: for a result that needs explaining or a decision. |

```json
{"jsonrpc": "2.0", "method": "notifications/lo9i/work_finished",
 "params": {"work": "photos", "origin": {"user_id": "owner", "thread_id": "…", "channel": "telegram"},
            "ok": true, "text": "Converted 3 photos to ~/Pictures/converted."}}
```

The end is told like a task's: the user gets `✅ <server>: <text>` (`⚠️` when it failed), and the
assistant a note that names the server, so it reads the text as the server's words. The text is cleaned
like a tool's result and shortened (`core/mcp/background.py`). Notifications whose params don't match are
dropped.

A local server runs on demand and stops after a while without calls (`core/mcp/on_demand.py`), which
would stop its work too. Between `work_started` and `work_finished` it isn't stopped as idle. When the
connection closes (the server crashed, or the daemon stopped), the work it had started no longer holds it.

The idle time is `MCP_IDLE_MINUTES` (10 by default). A server whose process does something between calls that isn't
work with an end (it holds a connection open, say) declares `keep_alive: true` in its server.yaml (`format: 10`): it
runs from the daemon's start and is never stopped as idle.

Local (stdio) servers can always send these notifications. A remote server may have no channel to lo9i
outside a request (the 2026-07-28 protocol over HTTP has none), and then they don't arrive.

## In the apps

`GET /conversations/<id>/background-work` (`core/agent/background_work.py`) lists everything a conversation started
that goes on in the background, running first, then scheduled, then ended: its subagents, its coding agents'
sessions, the MCP servers' work whose `work_started` gave its `origin` (`core/mcp/works.py`, the latest 20 ended kept
per conversation) and the checks the assistant scheduled for itself, those that ran included
(`core/conversation/checks.py`). The web app lists them in the conversation's side panel, which opens by itself when
something new starts; a card opens its detail in a tab beside the chat, and the count in the status bar opens the
panel again once closed. A local server's work still running when its process ends shows as stopped. Work sent without `origin` at
its start isn't listed; its end is told all the same.
