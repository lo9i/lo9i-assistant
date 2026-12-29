# Plugin calls

A plugin can call another plugin's read-only tools through lo9i: the projects page lists a project's GitHub issues and
Jira tickets with the github and jira plugins' tools. The other plugin keeps its keys: the caller never sees them, only
what the tool answers. lo9i reads it in `core/mcp/calls.py`; the route is `daemon/plugin_calls.py`.

## Declaring it

It's `calls:` in the plugin's `server.yaml`, the tools it calls by plugin, and it needs `format: 9`:

```yaml
format: 9
calls:
  github: [my_issues, search, get_issue]
  jira: [search_issues, get_issue]
```

A daemon from before `calls:` would run the plugin without them, so its calls would fail; `format: 9` keeps it from
being listed or installed there until lo9i is updated.

## Changing things

A tool that doesn't only read is declared apart, in `changes:`, with `format: 11`. The trips plugin keeps the user's
trips in their calendar with it:

```yaml
format: 11
changes:
  calendar: [create_event, update_event, delete_event]
```

It's called the same way, and runs without asking: no conversation is there to ask in. So a plugin calls one only for
what the user turned on in it (the trips page's Calendar switch, off for every trip until then), and changes only what
it made itself. lo9i refuses (403) a tool that asks first even on a trusted plugin (`approve:`), one only lo9i calls
and one it doesn't know yet, and logs each change.

### Sending an email

`lo9i` in place of a plugin's name is lo9i itself, with one tool, `send_email`, declared the same way. The trips page
sends a trip's PDF to the people the user picks with it:

```yaml
changes:
  lo9i: [send_email]
```

Its arguments are `{"to": [...], "subject": "...", "body": "...", "attachments": [...]}`: plain text, from the user's
default account, to at most 10 addresses, all of them seeing each other. `attachments` are paths of files in the
plugin's own data folder (`{data}`); any other is refused, so a plugin can't send out the user's files. What went wrong
comes back as a tool's error (`is_error`, `text`). Call it only when the user pressed send, having seen who it goes to
(`core/mcp/own_tools.py`).

## Calling

Every process lo9i runs for the plugin (its MCP server, its page, its channel) gets three variables, as a plugin that
sends notices does (`docs/plugin-notices.md`):

- `LO9I_URL`: the daemon's address on localhost.
- `LO9I_PLUGIN`: the plugin's name.
- `LO9I_PLUGIN_TOKEN`: its token, which reaches only `POST /plugins/<name>/calls` and its notices. It changes each
  time the daemon starts; the processes are started again with the new one.

```
POST $LO9I_URL/plugins/$LO9I_PLUGIN/calls
Authorization: Bearer $LO9I_PLUGIN_TOKEN
X-Lo9i-Client: projects

{"plugin": "github", "tool": "my_issues", "arguments": {"repo": "me/app", "limit": 50}}
```

The answer is the tool's: `{"is_error": false, "text": "...", "structured": {...}}`, `structured` null when the tool
gives none, `is_error` true with what went wrong in `text` when the tool failed.

lo9i refuses with 403 a call the plugin doesn't declare, a tool in `calls:` that doesn't only read with those arguments (its
`readOnlyHint`, or `lo9i/read_only_with` for those arguments; never one that asks first or that only lo9i calls) and
one it doesn't know yet (the other plugin never connected). It answers 503 while the other plugin is missing, off or
can't start, and 504 when it takes over `CALL_SECONDS` (60 s).

## What comes back is data

The answer is text other people wrote: an issue's title and body, a comment. Show it escaped, never as HTML or as
code, and never hand it to an agent as instructions. lo9i makes the call itself, not the model: no approval, the
user's choice of tools for the agent doesn't apply, and nothing of it reaches a conversation unless the user sends it
there. To have a coding agent work on what came back, ask the web app with a `ticket` in `lo9i:hand-to-agent`
(`clients/web/src/lib/pages.ts`): the app asks the user in its own dialog and writes the brief itself, the ticket as
background. With `feedback: true` beside the ticket, which is then a pull request whose text is its review comments,
failing checks and conflicts with its base, the brief asks to address them, and the app goes on in the conversation that already works on that
link. Send `lo9i:pressed` as the user presses the button, before reading the feedback, and it starts at once, without
the dialog: the browser tells the app whether the user really acted in the page, and each press is good for one ask,
within a minute. One task at a time works on a link: asked for again while it runs, from another tab too, nothing is
sent and its conversation opens (`daemon/work_conversations.py`, `POST /work-conversations/work`).

A page shows how that work goes by sending `{type: "lo9i:work-states", links: [...]}` (at most 100, https). The app
answers with the same type and `states`, by link: `{status, at}`, `status` one of `running`, `done`, `failed` and
`stopped`, `at` when it ended; links nothing was asked for are left out. It only reads lo9i's own records, so a page may
ask every few seconds while one runs. `{type: "lo9i:open-work", link}` opens the conversation that works on it.
