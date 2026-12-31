# A page's items in the sidebar

A plugin with a page in the web app can list what the page holds under it in the sidebar, as Chat lists the open
conversations: the hosts plugin's hosts, the projects plugin's projects. The last used comes first; a click opens the
page there. The user folds each list with the chevron on the page's row, kept per browser. lo9i reads it in
`core/mcp/page_items.py`.

It's `items:` under `page:` in the plugin's `server.yaml`, naming a tool of its MCP server:

```yaml
page:
  command: "{bin}/my-page"
  items: page_items
```

Mark the tool read-only (`readOnlyHint`). lo9i calls it itself; the agent never gets it, and the apps don't list it
among the plugin's tools. A daemon from before `items:` ignores it and offers the tool to the agent like any other, so it
needs no new `format:`; that daemon, updated, lists the items once the plugin is updated or installed again.

## The answer

lo9i calls it with no arguments. It answers a JSON object, as the tool's structured result or as its text:

```json
{
  "items": [
    { "id": "pi", "name": "pi", "path": "open/pi", "about": "me@pi.local", "used_at": "2026-11-04T10:00:00+00:00" }
  ]
}
```

- `id`: what the page calls it in `lo9i:item` (below).
- `name`: what its row says.
- `path`: its place on the page, as in `/pages/<name>?path=`: letters, digits, `_`, `-`, `.` and `/`, up to 200, and no
  query. The page opens with the item there.
- `about`: a few words for its tooltip, optional.
- `used_at`: when it was last used, ISO 8601 with its offset; null or left out for never. lo9i puts the last used first,
  and those never used after, in the order given.

Give them all: the sidebar shows the first few and links to the page for the rest. An error result, an answer lo9i can't
read, or one that takes more than `ANSWER_SECONDS` (15 s) leaves the list as it was, and is logged.

## When an item is used

The plugin keeps the times, in its own data, and sets one when:

- **the user opens the item on its page**, from the sidebar or on the page itself. The page's script says so to its own
  server with a request other than GET (`POST hosts/pi/used`), not while answering a GET: that request is what tells
  lo9i the order changed;
- **the plugin uses it**: a tool that works on it (a command run on a host), or its `task_environment` tool, asked as a
  coding task starts in a project's folder.

The web app asks for the list again, with no polling, on a `page_items` event: after any of the plugin's tools the agent
may call, or its `task_environment`, ran without an error, and after a request other than GET or HEAD through its page.
So items added, renamed or removed there show too.

## Which one the page shows

The page says it to the app around it, as it loads and each time another is picked, and the sidebar marks that row:

```js
window.parent.postMessage({ type: "lo9i:item", id: "pi" }, "*"); // null when it shows none
```
