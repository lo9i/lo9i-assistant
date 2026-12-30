"""Optional: a small decision model on the user's Ollama says which plugins a message probably needs, and their tools
are loaded before the main model answers, which saves it the step of calling load_tools (core/plugin_loading.py). It
only adds: the list of plugins and load_tools stay as they are, for what it misses and for when it can't answer
(docs/plugin-router.md)."""
