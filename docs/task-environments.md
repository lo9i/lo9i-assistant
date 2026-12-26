# Task environments

A plugin can keep the environment variables that coding tasks in a folder run with: the projects plugin's Environment of
each project, say `CLAUDE_CONFIG_DIR=/Users/me/.claude-work` for a company's Claude Code setup. lo9i reads it in
`core/mcp/task_environment.py`.

It's `task_environment:` in the plugin's `server.yaml`, naming a tool of its MCP server:

```yaml
task_environment:
  tool: task_environment
```

Mark the tool read-only (`readOnlyHint`). lo9i calls it itself; the agent never gets it, and the apps don't list it
among the plugin's tools. A daemon from before the section ignores it and offers the tool to the agent like any other, so
it needs no new `format:`; that daemon, updated, reads the section from the installed plugin when it starts.

## The call

lo9i calls it each time a task starts, whatever started it (the assistant, a message in a conversation handed to an agent,
a ticket or a pull request on a page), a follow-up's too, with one argument:

- `folder`: where the task works, a full path. Answer for a folder inside one you keep variables for as well.

## The answer

A JSON object, as the tool's structured result or as its text:

```json
{ "env": { "CLAUDE_CONFIG_DIR": "/Users/me/.claude-work" } }
```

`env` is empty for a folder with none. The task's worker gets the variables over its plugin's own (`docs/agent-plugins.md`),
and what it runs inherits them. Names starting with `LO9I_` are lo9i's and left out.

An error result, an answer lo9i can't read, or one that takes more than `ANSWER_SECONDS` (30 s) stops the task from
starting, with why: it would otherwise run without them, on another account say. While the plugin is off, tasks run
without them.
