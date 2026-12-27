# The Ask card

A plugin's web page can show lo9i's Ask card: a small question box. Its questions go to the assistant as a normal
conversation, one per plugin page, with a short text of what the page shows now. The answer streams in the card,
with a link that opens the whole conversation in the web app. Follow-up questions go on in the same conversation until
the user presses **New**. The inbox never sees them.

## Using it

Include lo9i's script, served to every page at `/_lo9i/ask-card.js`, and mount the card where it should go:

```html
<div id="ask"></div>
<script src="/_lo9i/ask-card.js"></script>
<script>
  lo9i.mountAskCard(document.getElementById("ask"), {
    getContext: () => `On ${state.network}, ${state.devices.length} devices, last test: ${state.verdict}`,
  });
</script>
```

`mountAskCard(element, options)` puts the card in `element`, replacing what's there, and returns `{ frame, destroy }`.

- `getContext`: a function returning, or resolving to, a short text of what the page shows now. The card calls it
  before each question. Keep it to a few lines of facts (up to 4000 characters are sent). Optional.
- `plugin`: the plugin whose conversation it is. By default, the page's own (the first part of its path, as lo9i
  serves it under `/<plugin>/`).

The card's frame stays hidden until the card has drawn, so a page shows nothing there while it loads or when lo9i
can't be reached. It sizes its frame to its content and follows the app's theme and language by itself. The card is a card of its own,
as the extras' pages draw theirs (their glass background, border and 16px radius) with a small title, "Ask the
assistant": put it where the page's cards go and give `element` the width it should take, with no frame around it.

The script's address is absolute (`/_lo9i/...`, not under the page's prefix). Include it as it is, without a `?v=`:
lo9i serves it `no-cache`, so a lo9i update reaches every page.

## How it works

The card isn't drawn by the page. `ask-card.js` frames the web app's own `/app/ask-card` inside the page. Only the
pages' origins and the web app's may frame it (`daemon/web_ui.py`): a browser checks every ancestor, and the page
is itself framed by the web app. So what the user types is the web app's, and the page's scripts, like
anything injected through data shown on the page, can't read it or send a question as the user. The page answers only
the card's request for its context (`lo9i:ask-card:context`) and hears the card's height (`lo9i:ask-card:size`)
(`clients/web/src/lib/askCard.ts`).

The card asks the daemon (`daemon/page_questions.py`):

- `GET /pages/<plugin>/conversation`: the page's conversation, or null.
- `POST /pages/<plugin>/questions` with `{text, context}`: sends the question to the page's conversation, a new one the
  first time, and answers `{thread_id, run_id}`. The card follows the run at `/runs/<id>/events`. 404 when the plugin
  has no page.
- `DELETE /pages/<plugin>/conversation`: the next question starts a new conversation. The old one stays in the list.

The question runs as a message of that conversation, on channel `web` (`core/agent/page_questions.py`). Its turn header
says it was asked from the plugin's page, and gives the context as data from outside the user
(`core/conversation/page_conversations.py`, `core/untrusted.py`). A page shows what others can name, like a Wi-Fi
network, so the run asks the user before anything that changes things.

## When the assistant needs an answer

An approval, a question or a server's form shows in the card, under what the assistant said, and is answered there
(`POST /threads/<id>/approvals`): the same dialogs as in Chat, drawn in place (`lib/ui/inlineDialogs.ts`). Writing
something else instead declines it, as in Chat, and a reply's choices show as buttons. The card shows what waits when
the page opens again too, and before sending an answer it checks that it still waits, since it may have been answered
in the conversation. Only a plugin to install or set up is left to the conversation, which has room for it.

The buttons are the web app's, so the page's scripts can't press them. A page could still cover or move the card to
mislead a click, as any page that frames another could; plugins are code the user installed, and a page must escape
the data it shows.

The card tells the web app around the page which conversation it's on (`lo9i:ask-card:conversation`): what's asked in
it isn't announced again while it's on screen, and a conversation the user wrote in from the card is listed in the
sidebar with the open ones, without leaving the page.
