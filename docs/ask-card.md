# The Ask card

The Ask card takes questions about what a page shows, asked without leaving it. Every page of the web app's Settings has
it ([below](#on-the-settings-pages)), and a plugin's web page can offer it. The web
app draws it, in the same place on every page: a small tab at the page's right edge, which opens a narrow panel over the
page without moving it. Its questions go to the assistant as a normal conversation, one per page, with a short
text of what the page shows now. The panel shows that conversation, with links to open it whole in Chat and to start a
new one. The inbox never sees it, and it's the panel's: the apps leave it out of their lists of conversations (the
sidebar, Conversations, Home, Open beside, the terminal app's), even while it's open in Chat, no message is routed to
it, and the nightly review never merges it into a skill's home. Its record says whose page it is (`Conversation.page` in
`core/conversations.py`: the plugin's name, or `settings:<tab>`), given when the first question starts it.

## Using it

Include lo9i's script, served to every page at `/_lo9i/ask-card.js`, and say the page can be asked about:

```html
<script src="/_lo9i/ask-card.js"></script>
<script>
  const ask = window.lo9i?.offerAsk?.({
    about: state.network,
    getContext: () => `On ${state.network}, ${state.devices.length} devices, last test: ${state.verdict}`,
  });
  // When what the page shows changes (another trip or host picked):
  ask?.about(state.network);
</script>
```

- `about`: a few words naming what the page shows now (the trip, the host picked), for the panel's header. Without it,
  the header says the plugin's name. `ask.about(text)` changes it. It can be a function returning them, called again each time
  htmx draws a part of the page, so nothing has to say that another one was picked.
- `getContext`: a function returning, or resolving to, a short text of what the page shows now, or a
  `fetch`'s answer holding it (`() => fetch("ask-context")`; one that fails gives only what `about` says). It's called before each
  question. Keep it to a few lines of facts (up to 4000 characters are sent). Optional.

There's nothing to place or style, and a page that doesn't call it has no tab. The tab covers 16px of the page's right
edge, halfway down (24px on a touch screen): keep controls out of there. The script's address is absolute (`/_lo9i/...`,
not under the page's prefix). Include it as it is, without a `?v=`: lo9i serves it `no-cache`, so a lo9i update reaches
every page.

## How it works

The panel is the web app's own (`clients/web/src/lib/ui/pages/AskPanel.svelte`), around the page's frame
(`PageAsk.svelte`), on another origin. So what the user types and the buttons they press are the web app's, and the
page's scripts, like anything injected through data shown on the page, can't read them, send a question as the user, or cover the panel. The script
only tells the app that the page offers the card and what it's about (`lo9i:ask-card:offer`), that the page is going away
(`lo9i:ask-card:gone`), and what it shows when the app asks (`lo9i:ask-card:context`) (`clients/web/src/lib/askCard.ts`).

The panel asks the daemon (`clients/web/src/lib/askExchange.svelte.ts`, `daemon/page_questions.py`):

- `GET /pages/<page>/conversation`: the page's conversation, or null.
- `POST /pages/<page>/questions` with a form of `text`, `context` and `files`: sends the question, and the files sent
  with it, to the page's conversation, a new one the first time, and answers `{thread_id, run_id}`. The panel follows the run as Chat does. 404 when
  there's no such page. `<page>` is the plugin's name, or `settings:<tab>`.
- `DELETE /pages/<page>/conversation`: the next question starts a new conversation. The old one stays, off the
  lists as it was.

The question runs as a message of that conversation, on channel `web` (`core/agent/page_questions.py`). Its turn header
says it was asked from the plugin's page, and gives the context as data from outside the user
(`core/conversation/page_conversations.py`, `core/untrusted.py`). A page may show what others can name, like a Wi-Fi
network, so the run asks the user before anything that changes things, unless the plugin says the data is the user's own.

## A page of the user's own data

A plugin whose page shows only what the user keeps there (their trips) says so in its `server.yaml`:

```yaml
page:
  command: "{bin}/trips-web"
  args: [--socket, "{socket}"]
  own_data: true
```

Its context is then given as the user's own, not as data from outside, and the question runs as one written in Chat:
nothing asks for approval only because it came from the page. What asks in Chat asks here too: a tool in `approve:`, one
that changes things on a plugin that isn't trusted, or anything after the reply reads text from outside.

Declare it only when nobody else can put text in what `getContext` returns: no names of networks or devices, output of
commands, messages, mail or web pages. Without it, or with a `server.yaml` lo9i can't read, the context stays data from
outside. lo9i reads it from the installed plugin's folder at each question (`core/mcp/page_data.py`), so it applies once
the plugin is updated; an older lo9i ignores it and goes on asking, so it needs no new `format:`.

Questions are written in Chat's own message box (`lib/ui/chat/Composer.svelte`), so an image pasted, files dropped on the
panel and files attached show and go with the question as in Chat. They can be sent without text.

The panel stays open or closed across pages and reloads, kept per browser. × closes it, and so does Esc, unless the page
has the focus: then Esc is the page's.

## On the Settings pages

Every tab of Settings has the card, in the same place: General, About you, Model, Context, Audio, Plugins, MCP servers,
Skills, System, Clients, Devices, Usage, Logs and Health, those with an address of their own (`/memory`, `/plugins`...)
included. It comes with the tabs (`lib/ui/settings/SettingsTabs.svelte` draws `SettingsAsk.svelte`, the same panel), so a new
tab has it once it's also in `core/settings_pages.py`. Each has a conversation of its own, `settings:<tab>`, which no plugin
can be named.

What a page shows is what its cards say of themselves (`lib/settingsShown.ts`): each calls `showsOnAsk(() => "...")` with its
own values, read as the question is asked, so the pick and the filters on screen are in it and nothing is loaded again. A new
card adds its line.

It's lo9i's own page and the user's data, so it's given as the user's own and the question runs as in Chat. So a card tells
only settings, names and counts: never a key, a token, a pairing code, or a command or address that may hold one, nor text
others can write (a log's lines, an error, an approval's text, a description). The assistant reads those with its tools.

## When the assistant needs an answer

An approval, a question or a server's form shows in the panel, under what the assistant said, and is answered there
(`POST /threads/<id>/approvals`): the same dialogs as in Chat, drawn in place (`lib/ui/inlineDialogs.ts`). Writing
something else instead declines it, as in Chat, and a reply's choices show as buttons. Before sending an answer the panel
checks that it still waits, since it may have been answered in the conversation. Only a plugin to install or set up is
left to the conversation, which has room for it.

While the conversation waits for the user, wherever it was asked, the tab has a dot. What's asked there isn't announced
again while the panel is open; while it's closed, a toast says it from any page. The sidebar doesn't list it.
