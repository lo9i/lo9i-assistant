# lo9i assistant

**Your own AI assistant, running on your computer.** Chat with it from Telegram, WhatsApp, Slack, the web or the terminal, and it handles your email, calendar, bills, servers and code. It remembers you across all of them.

Works with an Anthropic key, an OpenRouter key, any OpenAI-compatible API (including Ollama), or **just a GitHub Copilot subscription**. Gemini, Bedrock, Azure, Mistral and others can be picked in the app.

![lo9i web app](https://lo9i.com.ar/img/web-delegate.webp)

Website: [lo9i.com.ar](https://lo9i.com.ar/) · MIT licensed

## What it can do

- **One assistant everywhere:** terminal app, web app, Telegram, Slack and WhatsApp, in English and Spanish. Each topic has its own conversation, and a new message goes to the one it continues
- **Memory:** a profile of you, saved facts and past conversations, searched by meaning on your computer. Anonymous conversations (`/anon`) remember nothing and are deleted when closed
- **Takes the initiative:** a morning briefing, reminders, and a list of what you still have to do, kept up by nightly and weekly reviews
- **Home:** a page of cards you describe in your own words, filled from your plugins
- **Email and calendar:** read, search and send mail, new-mail alerts, CalDAV and macOS calendars
- **Life admin:** bills and due dates, trips, contacts, maps, Google Drive, a movie and TV watchlist, YouTube summaries and downloads
- **Voice:** voice messages transcribed on your computer, spoken replies, and live voice calls from the web app (these need an OpenAI key)
- **Your servers:** run commands on your Linux hosts in a shared terminal, with SSH tunnels, file copies and health alerts
- **Coding:** hand tasks to Claude Code or GitHub Copilot and keep chatting while they work, or to the *factory*, where several models debate the spec and plan before an agent builds it on a branch
- **Subagents:** several can work in the background at once, each telling the conversation when it's done
- **Scheduled jobs:** "every morning, send me what's due this week"
- **Safe by default:** risky actions ask for your approval first, and so do actions that change something after reading text from outside (web pages, mail). Commands can run in a Docker or Podman sandbox; passwords and keys set in the app are stored encrypted
- **Costs under control:** token usage by model, spending limits per job, conversation and day, and backup models for when a provider fails
- **Extensible:** everything is a plugin, built on MCP; skills from Claude Code and Codex can be imported

## Quick install

Linux, macOS, WSL2

```bash
curl -fsSL https://raw.githubusercontent.com/lo9i/lo9i-assistant/main/install.sh | bash
```

It downloads the assistant into `~/lo9i-assistant`, installs uv and the dependencies, and asks for your model provider and its key, which it saves in `.env` on that computer. If Claude Code or Codex have skills there, it asks once whether to import them. It links the `lo9i` command into `~/.local/bin` (adding that folder to PATH in your shell's profile when it isn't there) and installs its completion for bash, zsh or fish. On Linux with systemd it starts the assistant as a service, and says what to run if your user's services don't start at boot; on macOS it tells you how to start it. To update, run it again, or use Settings → General in the web app (`/host` in the terminal app).

`--dry-run` says what it would do and changes nothing; `--no-path`, `--no-completion` and `--skip-shell` (no shell profile changed) leave those parts out, and `--model-later` doesn't ask for the model, to set it in the app. Piped, pass them after `bash -s --`:

```bash
curl -fsSL https://raw.githubusercontent.com/lo9i/lo9i-assistant/main/install.sh | bash -s -- --help
```

## The lo9i command

| Command | What it does |
|---|---|
| `lo9i` | Opens the chat in the terminal, starting the daemon if it isn't running (and Ollama, when `.env` points at it; the web app is built first when its code changed) |
| `lo9i doctor` | Checks the setup: the daemon answering, the model's key, each plugin, email accounts, chat channels, the web app built, free disk space and the command on PATH, each with a fix. It works while the daemon is down too; `--json` prints it as JSON, and it exits with 1 when something fails. The apps show the same under Settings → Health (Check setup) |
| `lo9i daemon` | Runs the daemon in the foreground; `lo9i daemon restart` restarts the running one once no reply is in progress |
| `lo9i security audit` | Checks how exposed lo9i is: open ports, who can read its data, paired devices, what plugins run on this computer and whether commands ask first (`--json` too) |
| `lo9i export [path]` | Writes lo9i's data to a file sealed with a password, to move it to another computer |
| `lo9i import <file>` | Brings an export in and restarts the daemon to use it. If lo9i already has data here it stops, unless you pass `--force`, which keeps the old data in a folder beside it |
| `lo9i migrate <host>` | Moves lo9i to another computer over SSH, installing it there if it's missing |
| `lo9i clean` | Shows the disk lo9i takes and what cleaning would free; `--yes` cleans it |
| `lo9i completion bash\|zsh\|fish` | Prints the shell completion script |

## Requirements

- macOS or Linux
- git and curl; the installer adds [uv](https://docs.astral.sh/uv/) and Python 3.12
- Node.js, only to build the web app (without it, the web app isn't built)
- A model provider: an Anthropic API key, an OpenRouter API key, an OpenAI-compatible API, or a GitHub Copilot subscription

## Setup from a checkout

```bash
git clone https://github.com/lo9i/lo9i-assistant.git
cd lo9i-assistant
scripts/run.sh
```

The first run installs what's missing and asks for your model provider and its key. After that, `scripts/run.sh` opens the terminal app as `lo9i` does, building the web app first only when its code changed. The terminal app starts the daemon if it isn't running, and the daemon keeps running after the app closes, so the web app stays up at http://127.0.0.1:8765/app/.

`scripts/run.sh` never restarts a running daemon. After pulling or changing code, run `scripts/restart.sh`, which restarts it once no reply is in progress.

The daemon's log is `~/.lo9i/logs/daemon.log` (Settings → Logs in the web app, `/logs` in the terminal app). A crash before logging starts is in `~/.lo9i/logs/output.log`, shown there as `output`.

The model provider is set in the app (`/model`, or Settings → Model), which tests the key before saving, or in `.env`. The app's setting wins. These four can be set in `.env`:

| Provider | Settings |
|---|---|
| Anthropic (default) | `ANTHROPIC_API_KEY` |
| OpenAI-compatible | `PROVIDER=openai`, `OPENAI_API_KEY`, and `OPENAI_BASE_URL` for other servers (Ollama) |
| GitHub Copilot | `PROVIDER=copilot`, `COPILOT_GITHUB_TOKEN`, and Copilot model ids (`MODEL=claude-opus-5.5`) |
| OpenRouter | `PROVIDER=openrouter`, `OPENROUTER_API_KEY`, and OpenRouter model ids (`MODEL=anthropic/claude-opus-5.5`) |

The app also offers Google Gemini, Vertex AI, Azure, Amazon Bedrock, Mistral, Groq, DeepSeek, xAI, Ollama and more, installing each one's package when you choose it. A conversation can use a model of its own: `/use` in the terminal app, the model menu under the message box in the web app.

Other settings are listed in `.env.example`.

## Connecting things

Everything else is set up from inside the app, not in `.env`. Secrets are typed in dialogs, never in the chat, and the daemon keeps them encrypted.

| What | Terminal app | Web app |
|---|---|---|
| The model (provider, key, models) | `/model` | Settings → Model |
| Backup models, spending limits | `/backups`, `/limits` | Settings → Model |
| Telegram, Slack, WhatsApp (install the plugin, then set it up in its details) | `/plugins` | Settings → Plugins |
| Email (send and read, new-mail alerts): install the provider's plugin, then add accounts in its details | `/plugins` | Settings → Plugins |
| MCP servers | `/mcp` | Settings → MCP servers |
| Skills from Claude Code and Codex | `/import-skills` | Settings → Skills |
| Voice messages and spoken replies | `/audio`, `/spoken` | Settings → Audio |
| Live voice calls (web app only) | | Settings → Audio |
| Morning briefing and reviews | `/briefing` | Settings → General |
| Command sandbox (Docker or Podman) | `/sandbox` | Settings → General |
| Start at boot | `/startup` | Settings → General |
| Browsers on other computers | `/devices` | Settings → Devices |

Type `/` in the terminal app to list every command. You can also ask the assistant how to set something up.

The web app is served by the daemon at http://127.0.0.1:8765/app/. A browser must be paired before it can use the assistant, with a one-time code from `/devices`. While no browser has ever been paired, the code in `~/.lo9i/setup-code` works too, for a computer you only reach over the network. After that, a browser can also sign in with a passkey you added from it, or with a link emailed to you once an email account is connected.

For access from other computers, set the `HTTPS_*` settings in `.env`.

## Plugins

The official plugins live in [lo9i-assistant-extras](https://github.com/lo9i/lo9i-assistant-extras) and install from the app (`/plugins`, or Settings → Plugins). You can add other git repositories there too; what you install runs on your computer.

| For | Plugins |
|---|---|
| Chat | Telegram, Slack, WhatsApp |
| Email | Gmail, Microsoft (Outlook.com, Microsoft 365), iCloud, Yahoo, AOL, Fastmail, any other server |
| People | contacts (Google, CardDAV, Mac), phone (calls through your iPhone, macOS only) |
| Productivity | calendar, Google Drive (with Docs and Sheets), GitHub, Jira, maps |
| Money and travel | expenses, billing (Argentine invoices with ARCA), trips |
| Media | watchlist, YouTube, Hacker News |
| Coding | Claude Code, GitHub Copilot, projects, factory, the programmer skill |
| Subagents | researcher, coder |
| Computers and web | hosts, browser (one of the assistant's own), Wi-Fi radar (macOS only) |

New plugins are welcome. To write your own, start from the ones in that repository. [docs/index.md](docs/index.md) lists everything lo9i already offers; these documents cover what a plugin can do with it:

- [Agent plugins](docs/agent-plugins.md) and [task environments](docs/task-environments.md): bring a coding agent, or set the variables its tasks run with
- [Channel plugins](docs/channel-plugins.md): bring a chat channel
- [Plugin checks](docs/plugin-checks.md): check the values the user enters before they're saved
- [Today lists](docs/today-lists.md), [badges](docs/plugin-badges.md) and [the Ask card](docs/ask-card.md): show up in the briefing, on Home and in the sidebar, and take questions on the plugin's page
- [Cards](docs/page-cards.md): lo9i's card, the same on Home and in plugins' pages, moved, resized and collapsed by the user
- [Background work](docs/background-work.md) and [notices](docs/plugin-notices.md): tell the user when something ends or happens
- [Plugin calls](docs/plugin-calls.md): use another plugin's read-only tools
- [Login session](docs/login-session.md) and [downloads](docs/plugin-downloads.md): open apps on the Mac's screen, and count files downloaded inside `~/.lo9i` in lo9i's disk use

## For developers

### Running on another computer

From your development machine:

```bash
scripts/deploy.sh user@host
```

It builds the web app, copies the working tree to `~/lo9i-assistant` on the host and runs `install.sh` there. It never copies `.env`: the first time, `install.sh` writes one from `.env.example` on the host and stops, so you can fill it in and deploy again.

On Linux the daemon runs as the systemd user service `lo9i-assistant`, the same service `/startup` turns on. It starts at boot without anyone logging in only while lingering is on for that user (`sudo loginctl enable-linger <user>`, once). Its log is `~/.lo9i/logs/daemon.log`, as on macOS; a crash before logging starts is in `journalctl --user-unit lo9i-assistant`, which Settings → Logs shows as `output`.

### Data

Everything the assistant keeps is in `~/.lo9i`: the database (`lo9i.db`), the key that encrypts your secrets (`keys/`), uploads, local models (speech, memory search), the bash workspace, skills, plugins and their data, logs and the daemon socket. Some plugins also save files elsewhere, such as YouTube's downloads.

To move it to another computer, use `lo9i migrate`, `lo9i export` and `lo9i import`, or Settings → System in the web app.

### Development

```bash
uv run ruff format && uv run ruff check && uv run pyright
uv run pytest tests/core/test_speech.py            # offline
uv run pytest -m live tests/core/test_speech.py    # tests that need the network or large downloads
```

Name the test files to run: running the whole suite or a directory is refused.

For the web app, run `npm run check`, `npm test` and `npm run build` in `clients/web`. After changing an API route, run `npm run api` there to regenerate the client types.

- [`AGENTS.md`](AGENTS.md): layout, architecture rules and code rules
- [`BACKLOG.md`](BACKLOG.md): planned work
- [`clients/web/WEB.md`](clients/web/WEB.md): web app conventions

## License

[MIT](LICENSE).
