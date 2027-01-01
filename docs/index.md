# What lo9i already offers

Read this before adding anything to lo9i or a plugin, and reuse what's here. One line each; the file named says how it
works (docs in this folder; `core/` and `daemon/` are in `src/lo9i/`, `lib/` in `clients/web/src/`). Something not
listed may still exist: search the code, and `AGENTS.md` for how lo9i itself works, before saying it doesn't.
`tests/core/test_docs_index.py` fails when a doc, a page message or a server.yaml section is missing here.

## Plugin pages (`page:` in server.yaml)

A page is framed in the web app from its own origin, so it can't call lo9i's API. It asks for things with
`window.parent.postMessage({type, ...}, "*")`; the app's side is `lib/pages.ts` and `routes/pages/[name]`.

- **The look**: lo9i's colors, buttons, fields, cards, tables and dialogs in both themes, from `/_lo9i/page.css`, after `/_lo9i/theme.js`, which follows the app's theme ([page-assets.md](page-assets.md)). Don't copy them into a plugin; its own styles hold only what's its own.
- **Ask card**: also on every page of the app's Settings, where a card says what it shows with `showsOnAsk` (`lib/settingsShown.ts`). A tab at the page's right edge, drawn by the web app in the same place on every page, that opens a panel to ask about what the page shows; files are pasted, dropped or attached as in Chat; approvals and questions are answered there. `/_lo9i/ask-card.js`, then `lo9i.offerAsk({about, getContext})` ([ask-card.md](ask-card.md)). The script talks to the app with `lo9i:ask-card:offer`, `lo9i:ask-card:gone` and `lo9i:ask-card:context`.
- **Cards**: lo9i's own cards, one feature with their grid, the same as on every page of the app: each has a title bar with an icon, its title and its actions, and the user moves, resizes and collapses it; lo9i keeps the layout per plugin, with a way back to the original one. A card always comes in its grid, with all of it. `/_lo9i/card.js`, then `<lo9i-card name heading columns>` in a `<lo9i-cards key>`, with no script of the page's ([page-cards.md](page-cards.md)). Don't build a card, a box or a collapsing part in a plugin. The script talks to the app with `lo9i:cards:load`, `lo9i:cards:save` and `lo9i:cards:reset`.
- **Open a conversation**: the page's own from its Ask card; the one working on a link with `lo9i:open-work` `{link}`.
- **Hand work to a coding agent**: `lo9i:hand-to-agent` `{command, folder}` opens a conversation handed to it; with `ticket` `{tracker, key, title, url, text}` the agent works on it once the user says yes; with `feedback: true` too, it addresses a pull request, at once if `lo9i:pressed` was sent from the user's click. Chat shows what the agent was sent as one line, the whole text folded under it.
- **How that work goes**: `lo9i:work-states` `{links}`, answered with the same type and `{states}` by link.
- **Pick a folder**: `lo9i:pick-folder` `{id, start}` opens lo9i's folder tree, answered with `lo9i:folder-picked` `{id, folder}` (null when cancelled).
- **Show a folder, to browse and edit**: `lo9i:open-folder` `{folder, path?}` opens lo9i's folder panel over the page, its tree, git changes and code editor included, for any folder of the user's ([page-folder.md](page-folder.md)). Don't build a tree or an editor in a plugin.
- **Unsaved changes**: `lo9i:unsaved` `{unsaved}` (true or false, as it changes) has the app ask before going to another of its pages; for the rest (a reload, a link in the page) the page asks with its own `beforeunload`.
- **Theme**: `/_lo9i/theme.js` applies it: `?theme=light|dark` on the first address, then `lo9i:theme` `{theme}` messages when it changes.
- **Language**: `?lang=en|es` on the address; the page is loaded again when it changes.
- **Open at a place**: `/pages/<name>?path=titles/12`; a tool that gives `page_path` gets Home's items linked there (`core/home/model.py`).
- **Streams and WebSockets** pass through with no time limit (`daemon/pages.py`, `daemon/page_sockets.py`).
- **Count in the sidebar**: `badge:` ([plugin-badges.md](plugin-badges.md)).
- **What it holds, listed under it in the sidebar**: `items:` under `page:`, as Chat lists the open conversations, the last used first; the page says which one it shows with `lo9i:item` `{id}` ([page-items.md](page-items.md)).

## A plugin's server.yaml

The format, with an example of every section, is at the top of `core/mcp/install.py`; format numbers are in
`core/repositories/formats.py`.

- **What it is**: `name`, `description`, `version`, `category`, `icon`, `platforms`, `format`, `steps`, `translations`.
- **Its MCP server**: `command`, `args`, `env`, or `url` and `headers`; `keep_alive` to stay running while idle.
- **Its tools**: `include`, `exclude`, `trusted`; `approve` asks before each call; `outside` marks results as text from others.
- **Its settings**: `fields` (secret, optional), encrypted and edited in the apps; `check` tries them before saving ([plugin-checks.md](plugin-checks.md)); `oauth` signs in with Google (`core/mcp/plugin_oauth.py`).
- **Its page**: `page`, `badge`, and `items` in `page` (above); `own_data: true` in `page` when what its Ask card gives is only the user's own data, so its questions run as in Chat ([ask-card.md](ask-card.md)).
- **The user's day**: `today` feeds the briefing, the nightly review and Home without a model ([today-lists.md](today-lists.md)).
- **Telling the user something on its own**: `notify`, by chat or email ([plugin-notices.md](plugin-notices.md)).
- **Work that goes on after a tool answers**: `work_started` and `work_finished` notifications ([background-work.md](background-work.md)).
- **Other plugins' tools**: `calls` for those that only read, `changes` for those that change things ([plugin-calls.md](plugin-calls.md)).
- **A chat channel**: `channel` ([channel-plugins.md](channel-plugins.md)). **Mail providers**: `email` (`core/integrations/email/providers.py`).
- **A coding agent**: `agent` ([agent-plugins.md](agent-plugins.md)); `task_environment` sets a folder's variables for its tasks ([task-environments.md](task-environments.md)). **A named subagent**: `subagent` (`core/mcp/subagents.py`).
- **Logins and keys of lo9i's**: `model_login` (Copilot's), `ssh_agent`, `data_key` to encrypt its data (`core/mcp/data_key.py`).
- **This computer**: `login_session` opens apps on the Mac's screen ([login-session.md](login-session.md)); `downloads` counts the files it downloads inside `~/.lo9i` in Disk use ([plugin-downloads.md](plugin-downloads.md)); `ssh_hosts` gives lo9i the hosts it keeps (`core/mcp/ssh_hosts.py`).
- **A skill**: a `SKILL.md` beside server.yaml comes and goes with the plugin.

## In a conversation

- **Ask the user**: approvals (`core/tools/approval.py`), options (`ask_user`), a form or a link from an MCP server (`core/mcp/elicitation.py`), buttons under a reply (the choices marker, `core/conversation/choices.py`).
- **Work in the background**: subagents (`delegate`), coding tasks (`start_task`), checks for later (`follow_up`, taken back with `cancel_follow_up`), scheduled jobs (`core/jobs/`).
- **Files**: attachments and files a tool returns, shown in a tab beside the chat (`lib/ui/chat/attachments/AttachmentView.svelte`), and the folder panel, whose files open in the app's code editor, as tabs beside the chat (in the panel over a plugin's page), and are saved there (`core/attachments.py`, `core/handed_folder/`, `lib/editor/codeEditor.ts`).
- **Looking at an image or a video on this computer**: `view_image` shows the model an image file, or a video's frames as one contact sheet with their times (`core/tools/view_image.py`, `core/videos.py`); any tool returns images the same way, as references in its result's artifact (`core/attachments.py`), scaled down and turned into a format models take (`core/images.py`).
- **Plugins' tools ahead of time**: they load on demand (`load_tools`, `core/plugin_loading.py`); the optional plugin router has a decision model on the user's Ollama pick those a message probably needs and loads them before the reply, by each skill's `description` (`core/plugin_router/`, [plugin-router.md](plugin-router.md)).
- **Memory and search**: saved facts and past conversations (`search_memory`), open loops and reminders (`core/proactive/`).
