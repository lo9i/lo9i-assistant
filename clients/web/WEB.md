# WEB.md

Conventions for the web UI (SvelteKit, `web/`).

## Default page layout: list and details

A page that shows a collection (jobs, conversations, files) uses the list-and-details layout.
References: `src/routes/jobs/+page.svelte`, `src/routes/files/+page.svelte`, and in Settings
`src/lib/ui/settings/DevicesTab.svelte`. Every box on a page is one of lo9i's cards (below): none is drawn by the page.

- `TopBar` with the page title. The page's main action (New conversation, Pair a browser) goes in
  its `actions` snippet as a `btn--primary` with an icon, its label wrapped in `hide-narrow`.
- `.cards-page` (as wide as the app's pages, centered; the page scrolls) holds a `CardGrid` with an id of its own, and the
  cards right in it.
- The table's: `<Card columns="rest" flush scrolls>` with its title, a `sub` ending in "Click one to see it on the right.", and
  a count `pill` or the search in `status`; in it, a `data-table data-table--picks`. It's never taller than the window, its
  rows scrolling under a header that stays.
- A list that grows without end (notifications, conversations) loads a page at a time as it's scrolled:
  `pagedResource` (`src/lib/daemon.svelte.ts`) with `ListEnd` after its items, its search done by the daemon, and the
  item picked read by its id when the list may not have loaded it.
- Rows are selectable: clicking a row picks it, the picked row has the `selected` style (tinted,
  accent bar on the left). Until the user picks one, select a sensible default (this browser, this
  tab's conversation, the first job).
- Beside it, one column: a `Card` for the selected item, its status or toggle in `status`, a `dl.facts` of `micro-label` terms
  with values right-aligned, then its actions (`btn--sm`; destructive ones `btn--danger` and confirmed with `Confirm`).
  More of it (runs, messages) goes in a card of its own; one that scrolls inside (a conversation) gives its content a height.
- Empty and error states: `EmptyState` with an icon in the table and in the details column;
  load errors as `error-text pad`.
- Narrow: the grid goes down to one column, and columns that the details card also shows get `hide-narrow`, which hides them in
  a card the user made narrow too.

The conversation page (`src/routes/conversations/open`, `src/lib/ui/chat/board/Columns.svelte`) shows several
conversations side by side, where the user is when they want a second one: Open beside in its top bar picks one
(`BesidePicker.svelte`), the sidebar's conversations have Open beside and can be dragged onto the page, and a card's
Open beside goes there too (`openConversation.ts::openBeside`). Up to three conversations, each a whole `ChatPanel` on a
conversation open in the tab (`OpenChats.opened`), in groups (`Layout.groups`): columns side by side, each holding one
or more stacked, or rows stacked, each holding one or more side by side, so the page can be split in half with two
stacked in one half. Dividers resize them both ways; each closes, and any one expands to the page's whole room for conversations (the top bar and sidebar stay) until its
button or Esc;
Stack and Side by side in the top bar turn columns into rows and back (`arrange`). A conversation dragged by its header,
or from the sidebar, dropped on one takes the half of it it's dropped on (`edgeOf`, `docked`): beside it in its group,
or a group of its own. The one the user is in is the conversation shown, which the sidebar names, the top bar saying
how many are shown; showing one that isn't there shows it alone, and the others come back with one of them. A new
conversation started there joins them (`startNewHere`). Below
900px one shows at a time, picked from tabs. Chat's list also shows the conversations as cards (its top bar's List /
Cards, `ConversationBoard.svelte`): each conversation is one of lo9i's cards with its last messages, a live status and a
small composer, and expands to the whole page. The rules are pure functions (`src/lib/chat/cardLayout.ts`: `columnsOf`, `besideOf`),
that layout kept per browser (`src/lib/conversationLayout.svelte.ts`); the cards' own by the daemon, as every page's.

Home (`src/routes/home/+page.svelte`) is a grid of lo9i's cards, one per section, saved by the daemon with their order,
width and whether they're collapsed. The card and its grid are the same as in plugins' pages: `<lo9i-card>` and
`<lo9i-cards>`, custom elements from `src/lib/card.ts` (`docs/page-cards.md` at the repo root says what they do and take). A
new grid of cards uses them, and a new card feature goes in them, never in a page. The Conversations card (`CONVERSATIONS`) is
drawn live instead of from its result (`src/lib/ui/home/HomeConversations.svelte`): the most recent conversations
(`src/lib/homeConversations.ts`); removed, the editor of a new section offers it back.

Every other card of the app, on its pages and in Settings' tabs, is `src/lib/ui/Card.svelte`: lo9i's card (`<lo9i-card>`), right in its page's `CardGrid.svelte` (`<lo9i-cards>`), so the user
moves, resizes and collapses it, and the daemon keeps each page's layout (`src/lib/settingsCards.svelte.ts`). It takes an `id`
of its own, which never changes, since the layout goes by it; `title`, `sub`, an `icon`, and `status` for what goes at the
right of the title bar; `columns` for its width until the user changes it (`half`, `full`, `rest` for a table beside its
details); `flush` for a table, from edge to edge; and `scrolls` for one never taller than the window. A new one uses it, with
no header, padding or surface of its own, and nothing between it and the grid. The user sets its width, so what's in it is
laid out by `@container card`, not the window's width (`hide-narrow` follows both).

An icon button's tooltip is lo9i's own (`{@attach tooltip(...)}`, `src/lib/tooltip.ts`), never `title`, which shows late.
The sidebar's say what each page is for (`nav.about` in the locales): a new page, or an app in the extras with a page
(`src/lib/ui/navAbout.ts`), gets a line there.

## Text and languages

The app's own text is in English and Spanish (`src/lib/i18n.svelte.ts`). No text a user reads is written in a
component: each is a key in `src/lib/locales/en.json` and `es.json`, shown with `t("area.key", { name: value })`.
Keys are typed from `en.json`, so `npm run check` fails on one that doesn't exist; `src/lib/i18n.test.ts` fails when
a key is in one file and not the other, or their placeholders differ. A text with a count is an object of plural
forms (`one`, `other`), picked by `count`. A list of labels keeps keys (`Key`) and calls `t` where it renders, so
the page follows a language change at once. Dates, numbers and lists go through `formatDate`, `formatNumber`,
`formatList` and `languageName`, never `toLocaleString()` or a fixed locale. Text the daemon sends shows as it comes:
every request says the language the app shows (`X-Lo9i-Language`, `lib/api/transport.ts`), which the daemon writes
its errors and the rest of its answers in (a plugin's steps, a skill's problems); notifications, alerts and Home
are in the language chosen in Settings, which auto makes English there.
