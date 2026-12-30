# The look plugins' pages share

lo9i serves every plugin page its own look and theme, so a page carries no copy of them. They're the web app's: the same
colors, sizes, buttons, fields, cards, tables and dialogs, in light and dark.

| File | What it does |
| --- | --- |
| `/_lo9i/theme.js` | Follows the app's theme: `data-theme="light"` on `<html>` when the app is light. |
| `/_lo9i/page.css` | The look. |
| `/_lo9i/ask-card.js` | The Ask card ([ask-card.md](ask-card.md)). |
| `/_lo9i/card.js` | lo9i's card, moved, resized and collapsed as on Home ([page-cards.md](page-cards.md)). |

## Using them

```html
<head>
  <base href="{{ prefix }}/">
  <script src="/_lo9i/theme.js"></script>
  <link rel="stylesheet" href="/_lo9i/page.css">
  <link rel="stylesheet" href="static/app.css?v={{ version }}">
</head>
<body class="plain">
```

- `theme.js` goes first and isn't deferred, so the page is never drawn in the other theme. With it a page needs nothing
  else for `?theme=` and `lo9i:theme`.
- `page.css` goes before the page's own styles, which hold only what's the page's own: a rule of its own for the same
  selector wins. Take colors and sizes from its variables (`--color-text-muted`, `--color-border`, `--radius-md`), so both
  themes work.
- The addresses are absolute and without a `?v=`: lo9i serves these files `no-cache`, so a browser asks each time and a
  change in lo9i shows at once (answered 304, with no content, while they're the same).
- The page's background stays transparent: the app's shows through its frame.
- Say `format: 12` in `server.yaml`. An older lo9i doesn't serve these files, and then it says to update lo9i instead of
  showing the page without its look.

A page opened outside lo9i (its process run alone) doesn't have them.

## Two ways to write the page

- **`<body class="plain">`**: plain elements take the look by themselves: `button` (`.primary`, `.ghost`, `.danger`,
  `.small`), `a.button`, `input`, `select`, `textarea`, a `label` over its field, `h2`, `details`. The one for a page of forms and lists.
- **Without it**: classes, as in the web app: `.btn` with `.btn--primary`, `--neutral`, `--ghost`, `--quiet`, `--danger`,
  `--sm`, `--xs`; `.input`, `.select`; `.surface--glass`. The one for a page that draws its own controls.

In both:

- **Top**: `.topbar` (a bar with a title or tabs, and `.actions`), `.page-head` (one screen's title), `.container`,
  `.tabs` with `.active`.
- **Text**: `.text-heading`, `.text-label`, `.text-meta`, `.text-caption`, `.micro-label`, `.muted`, `.faint`, `.ok`,
  `.warn`, `.danger`, `.small`, `.mono`.
- **Boxes**: only lo9i's cards ([page-cards.md](page-cards.md)), a table with the details of the row picked included: a
  `.data-table` in a `<lo9i-card columns="rest" flush scrolls class="lined">` and a `<lo9i-card class="details">` (its `dl`,
  `.part`, `.actions`) beside it. A row's name is a `.row-button`; the row picked is `.selected`.
- **State**: `.pill` with `.pill--ok`, `--warn`, `--danger`, `--accent`; `.status-dot`, its color in `--tone`; `.spinner`.
- **Fields**: `form.fields`, `.form-grid` with `.wide`, `.segmented`, `.choices` of `.choice`, `.hint`.
- **Dialogs and notes**: `dialog.modal` with `.modal-foot`; `.toast`, with `.problem` for what went wrong.
- With `plain` only: `.list` of `.row` (`.main`, `.title`, `.amount`, `.actions`), `.filters`, `.tag`,
  `.empty`, `.error`, `.banner`, `.notice`.

`.split`, `.table-card`, `.toolbar`, `.column`, `.surface--glass`, `.card` and `.tile` are what pages drew their boxes with before the
cards. They stay for pages already installed; a new one doesn't use them.

The extras' projects page is an example of `plain`, their hosts page of classes.

## Changing them

They're in `src/lo9i/daemon/page_assets/`, served to paired devices by `daemon/pages.py`. Every plugin's page uses them, so
a class renamed or taken out breaks pages already installed: add instead. The colors and sizes are copied from the web
app's `clients/web/src/app.css`; `tests/daemon/test_page_assets.py` fails when they stop agreeing. What only one plugin needs
stays in that plugin.
