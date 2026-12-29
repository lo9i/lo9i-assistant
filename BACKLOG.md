# Backlog

Open work, tackled one at a time. Finished items are deleted and the remaining codes renumbered. Items waiting
for something to happen before they're worth doing are under To revisit, with what brings them back.
A = action, L = to revisit later, G = memory gap, H = context improvement, Q = open question, R = risk.

## Actions

- A1. The terminal app can't show what the model received yet: the web app shows a user message as received (ⓘ on its bubble, `GET /conversations/<id>/messages/<message id>/received`) and the conversation's context (Context in its header, `GET /conversations/<id>/context`); give the terminal app the same, a key on a message and a `/context` screen. A message shown live in the web app finds its id by its place from the end of history (`chat/received.ts::messageIdOf`); a `run` event carrying the user message's id would make that exact.
- A2. The install dialogs (web and terminal) don't say which other plugins' tools a plugin reads through lo9i (`calls:`, `core/mcp/calls.py`), as they say a plugin uses the Copilot login or the ssh agent: carry `calls` on the browsed candidate and on `McpServerStatus`, and list them ("Reads GitHub: my_issues, search, get_issue") in both apps' install and details views.
- A3. The terminal app doesn't list everything a conversation has in the background, as the web app's status bar and panel do (`GET /conversations/<id>/background-work`): `/subagents` shows its subagents and coding sessions, but not plugins' work (downloads) nor how scheduled checks went.

## To revisit

Not worth doing yet; each item says what was done and when to look at it again.

- L1. Plugins repeat the code their protocol needs: Telegram and Slack each have `daemon.py` and `runner.py`, Claude Code and Copilot each have `task_folder.py`, so a protocol change means changing every copy. Done: the extras' `tests/test_shared_code.py` (run by their pre-commit hook) fails when the copies differ, and lists the differences meant to be there. Left: publish one small client per protocol on PyPI, which each plugin's `uv.lock` pins. Revisit when a third channel or agent plugin comes, or a protocol changes again.
- L2. Windows. Nothing runs there today: the terminal app reaches the daemon only through a Unix socket (`client/connection.py`), and `/startup` knows only launchd and systemd (`daemon/startup.py`).
  - Daemon connection: a named pipe or localhost with a paired device instead of the Unix socket.
  - Startup: a Task Scheduler task or a Windows service as a `daemon/startup.py` backend.
  - Clipboard: `client/clipboard/windows.py`, pasting files, images and text with PowerShell (`Get-Clipboard -Format FileDropList`, `System.Windows.Forms.Clipboard.GetImage`) and copying with `Set-Clipboard`.
  - Bash tool, data paths and `install.sh`: decide between native Windows and running under WSL.
  - Revisit when someone asks to run lo9i on Windows.

## Open questions and risks

- R1. Bash runs on the host as the daemon's user. It can read `~/.lo9i` (including the database with the Telegram token, the email password and MCP servers' keys) and that user's other files. Only dangerous-command approvals stand in the way. With remote access, a stolen paired device can reach this too until it's revoked. A paired device that adds or changes a local MCP server now waits for the owner's approval on a chat channel (`core/mcp/owner_approval.py`). The bash tool can now run in a container (Settings → General, `core/sandbox/`), but it's off by default, and local MCP servers and plugins' processes (`core/mcp/process.py`, channels, pages, agent workers) still run on the host with full access. Options: run the daemon as a dedicated user with little else on the host, turn the sandbox on by default where a runtime answers, and run local plugin processes in containers too.
- R2. Text from outside is marked as data and a run that read some asks before it changes things (`core/untrusted.py`, `core/tainted.py`), but some outside text isn't marked yet: MCP tool descriptions, a conversation handed to a coding agent (its replies are the agent's), tool outputs indexed before the markers existed. The taint lasts until the next user message, while what was read stays in the context until it's trimmed: an instruction planted for "the next message" isn't caught. A server whose tool list keeps changing starts a new epoch at each message (a prompt cache miss each time). A server also names the conversation its finished background work is told to by sending back the call's `_meta["lo9i/origin"]` (`core/mcp/background.py`), which isn't signed: it can put a note in any conversation whose id it learned from a call.
- R3. The folder panel beside a conversation not handed to an agent reads the whole home folder (`GET /folders/home`, `.../file`), saves any text file in it the tree shows (`PUT /folders/home/file`; `~/.zshrc` or a script there then runs as the user), as in any other folder of the user's (`/folders/at?folder=`, which plugins' pages open), and deletes any file in it the tree shows once deleting is turned on in Settings → General (`DELETE /folders/home/file`, off by default), hiding only what the agent folder's panel hides (.git, node_modules, .venv, what git ignores): a paired device can preview `~/.ssh` keys, `~/.lo9i/keys/secrets.key` with `~/.lo9i/lo9i.db` (every secret `core/secret_store.py` keeps), cloud credentials. Through chat it could already have the agent read them (R1), but this needs no model and no approval. Decide what the home folder leaves out (lo9i's data folder, its keys, known credential folders, or hidden files unless asked, as the /claude folder picker does) and whether its file previews, saves and deletions should need the device to be on the Unix socket or confirmed.
- Langfuse: run the self-hosted stack and set keys.
