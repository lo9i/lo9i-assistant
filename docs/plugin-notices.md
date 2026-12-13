# Plugin notices

A plugin that works on its own, with no conversation to answer in (the hosts plugin's health checks), tells the
user something by asking the daemon to send it. It declares so in its server.yaml:

```yaml
notify: true
```

Its processes (MCP server, page, channel, agent worker) then get, added when they start and never saved:

- `LO9I_URL`: the daemon's address, `http://127.0.0.1:<port>`;
- `LO9I_PLUGIN`: the plugin's name;
- `LO9I_PLUGIN_TOKEN`: its token, which reaches only its own notices. It changes with every daemon start, and the
  processes the daemon starts get the new one.

## Sending one

```
POST $LO9I_URL/plugins/$LO9I_PLUGIN/notices
Authorization: Bearer $LO9I_PLUGIN_TOKEN
X-Lo9i-Client: $LO9I_PLUGIN

{"text": "web1: https://example.com answers HTTP 500", "channels": ["telegram", "email"],
 "subject": "web1: site down", "email_to": ""}
```

- `text`: up to 4000 characters.
- `channels`: chat channels by name (`telegram`, `slack`, `whatsapp`...) and `email`. Each goes on its own: one
  failing doesn't keep the others from going.
- A chat channel sends to the user's own chat there, as the assistant's `send_message` does, and records it as
  sent there, so the assistant knows of it when the user answers.
- `email` sends from the user's default email account, with `subject` (the text's first line when empty), to
  `email_to`, which must be one of the user's own addresses (an account's); the default account's when empty.

Like every request to lo9i it carries `X-Lo9i-Client` (any name; the plugin's will do), or lo9i answers 403.

The answer says how each went, in the order given:

```json
{"deliveries": [{"channel": "telegram", "ok": true, "detail": "sent to your chat (1 message(s))"},
                {"channel": "email", "ok": false, "detail": "No email account is set up."}]}
```

`ok` is true only when the channel took it: the chat channel's sender or the SMTP server accepted it. 403: another
plugin's token. 404: the plugin isn't on or doesn't declare `notify: true`.
