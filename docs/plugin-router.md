# Plugin router

Plugins' tools load on demand: the system prompt lists each plugin and the model calls `load_tools` for the one it needs
(`core/plugin_loading.py`), which costs a step. The router saves that step: before the model answers a message, a small
decision model on the user's Ollama says which plugins it probably needs, and their tools are loaded as `load_tools`
would. It's optional, off until the user turns it on in Settings → Model (Loading plugins ahead) or `/model`, and it only
adds: the list of plugins and `load_tools` stay as they are, for what it misses. The code is `core/plugin_router/`.

## What it asks

One request to `POST <url>/v1/systemone`, with a yes-or-no question for each plugin or group of tools the conversation
hasn't loaded:

```json
{ "model": "d1", "state": "is the pi up?",
  "questions": { "hosts": { "type": "noul", "instructions": "Does answering this need tools for: ...?" } } }
```

`state` is the user's message, without its turn header and notes, after the start of the one before it, so a follow-up
makes sense. The answer gives each question's `noul`, how likely its yes is; every plugin from the threshold on (0.3) is
loaded, and stays loaded as any other does, never asked about again.

A plugin's question says what it's for with its skill's `description`, which says when to use it: write it with the
words a user would, since it decides whether the router finds the plugin. Without a skill it's the `description` in its
`server.yaml`; the assistant's own groups (email, jobs) have theirs in `prompts/plugin_router_groups.md`; a server added
by hand is asked about by its tools' names.

Scheduled runs aren't routed: they start with the plugins their job names.

## When it can't answer

With no Ollama there, no such model or an answer that can't be read, the turn goes on without it, and the log says so
once (at INFO), until it answers again or its settings change. A turn waits `WAIT_SECONDS` (3 s; about 20 plugins take
1.9 s on an M-series Mac, in proportion to the length of their descriptions). A request that takes longer is left to end
on its own, without asking anything else meanwhile: Ollama drops a model it's still loading when the request goes away,
so cancelling it would leave a slow model never ready.

Loading tools changes the tool list, so the prompt cache misses once, as with `load_tools`; a message that needs nothing
new changes nothing.
