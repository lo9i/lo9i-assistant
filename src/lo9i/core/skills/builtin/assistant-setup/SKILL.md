---
name: assistant-setup
description: How to set up and connect the assistant (the model and its key, email sending, reading and new-mail alerts, Telegram and Slack (chat channel plugins), MCP servers, installing skills and MCP servers from a repository, audio, start at boot, its name) from the terminal app, the web UI, Telegram or Slack. Use it whenever the user asks how to configure or connect something, or a tool says something isn't set up.
---

Give the user the exact steps below for the channel in the latest turn header (`cli` is the terminal app, `web` the web UI, `telegram` Telegram, `slack` Slack). Quote commands and menu names exactly. If what they ask isn't covered here, say you don't know how rather than guessing; never describe steps as "usually" or "something like".

Where things are:

- Terminal app: slash commands typed in the message box. Typing `/` lists them.
- Web UI: http://127.0.0.1:8765/app/ in a browser on the computer running the assistant; from other devices, its HTTPS address (`HTTPS_HOST` and `HTTPS_PORT` in its `.env`), after pairing the browser once with a code from `/devices`, or signing in there with a passkey or a link emailed to the user's address (an email account's, or the one in About you). The very first browser, before any is paired, enters the setup code instead (on an appliance, printed on its label; otherwise in `~/.lo9i/setup-code`). Settings is in the sidebar, with the tabs General, About you, Model, Context, Audio, Plugins, MCP servers, Skills, System, Clients, Devices, Usage, Logs and Health.
- Telegram: only chatting, `/clear` (start a new conversation) and `/start`. Nothing can be set up from Telegram; send the user to the terminal app or the web UI.
- Slack: only chatting in the app's DM, and `/clear` (start a new conversation). Nothing can be set up from Slack; send the user to the terminal app or the web UI.

## The model (provider and its keys)

Terminal app: `/model`. Web UI: Settings → General → Model.

1. Choose the provider. Anthropic, GitHub Copilot (a GitHub token of an account with a Copilot subscription; its model ids use dots, like `claude-opus-5.5`), OpenAI-compatible servers (OpenAI, or another server such as Ollama, with its URL) and OpenRouter (an API key from https://openrouter.ai/settings/keys; its model ids name their provider, like `anthropic/claude-opus-5.5`) are built in. Every other provider LangChain supports is listed too: Google Gemini and Vertex AI, Azure OpenAI and Azure AI Foundry, Amazon Bedrock, Mistral, Groq, DeepSeek, xAI, Together, Fireworks, Perplexity, Cohere, NVIDIA, Upstage, Baseten, Meta, IBM watsonx, Ollama, LiteLLM and the LangSmith gateway.
2. Fill in what the provider asks for. Each shows its own fields: usually an API key; Azure an endpoint, key and API version (the model is the deployment's name); Bedrock an AWS region and access keys; Vertex AI a project, region and a service account's JSON key. Secret fields are typed only there, never in the chat.
3. The main and worker models are filled in with suggestions where there are any; in the web UI, GitHub Copilot and OpenRouter also list their models to pick from (OpenRouter only those that can use tools). Otherwise type the provider's model ids. The worker model writes summaries and titles and can be cheaper.
4. Choose **Save and test**. A provider used for the first time has its package installed first, which can take a few minutes. Then each model is asked to answer once; a wrong key or model id is reported right away and nothing changes.

Saved in the app, the model overrides the one in `.env` and is used from the next message on. **Use .env instead** goes back to `.env`. To change only the models, leave the secret fields empty: the saved ones are kept. Prompt caching only works with Anthropic.

## Email (sending and reading)

When no email account is connected, call set_up_email: it asks the user for their provider, installs that plugin and opens its account form in the chat (terminal app or web UI). Each mail provider is a plugin in the Communications category: install it first in Plugins (terminal app `/plugins`, web UI Settings → Plugins), from the extras: gmail, icloud, yahoo, aol, fastmail or microsoft, or custom-email for any other server (your own domain, a work server). Its accounts are then in that plugin's details: in the terminal app, select the plugin and choose Accounts; on the web, the plugin's Accounts section. An account belongs to its provider's plugin: while the plugin is off or removed, its accounts aren't used, and removing the plugin with its data deletes them. Any other server goes through the custom-email plugin: its accounts take the servers the user types.

The user can connect several accounts (personal, work), each with an optional name; the first one is the default, used whenever no account is named, and any other can be made the default. To add one, "Add an account":

- Gmail, iCloud Mail, Yahoo Mail, AOL Mail, Fastmail: enter only the email address and the app password. The dialog explains how to create the app password and links to the page. The assistant can then both send and read mail.
- custom-email (any other server): SMTP host, port (587, or 465), user name (usually the full address), password (an app password for most providers), the address to send as, and the IMAP host for reading mail (TLS on port 993; left empty, the assistant only sends).
- Outlook.com / Microsoft 365, and Gmail's "sign in with Google": signing in instead of a password (OAuth), with an OAuth app of the user's own (steps below). The dialog asks for the address, the app's client ID and client secret, and shows the redirect URI to register. Sign in opens Google's or Microsoft's page; after signing in, the browser comes back to the assistant and the account shows up. In the terminal app the redirect is the assistant's web UI on its own computer (`http://localhost:8765/app/oauth`); when the browser is on another computer (the terminal app over SSH), the user pastes the address the browser ended on and chooses Finish.

Then Connect. The assistant tries to log in right away and says whether it worked. A rejected login means a wrong user name or password (for Gmail, usually the account password instead of an app password). Other errors, such as certificate or connection errors, are problems in the assistant itself: tell the user the exact error and that it needs fixing in the assistant, and never suggest Terminal commands, installing packages or changing Python to work around it. One list, in `/email` (terminal app) or Settings → General → Email (web UI), holds the addresses the assistant may email without asking, from any account; the user's own accounts are always allowed, and anyone else needs the user's approval. An account marked "needs sign-in" (its saved password can no longer be read, or its OAuth sign-in stopped working) is fixed with Change sign-in; an OAuth account signs in again with its saved client ID and secret. Rename changes only an account's name (unique; the assistant uses it to pick the account), without signing in again. Removing an account deletes its saved password.

Once an account can read mail, it has **New mail alerts**: Don't announce, or one of the installed chat channels (Telegram, Slack). A short message with the account's name and the sender and subject of each new email then arrives there. For anything smarter ("tell me only when my bank writes", "summarize newsletters"), the user asks the assistant for a job that runs on new mail; jobs watch the default account.

Getting the app password:

- Gmail: turn on 2-Step Verification in the Google Account, then create one at https://myaccount.google.com/apppasswords and paste its 16 characters without spaces. The normal Gmail password doesn't work.
- iCloud Mail: an app-specific password from https://account.apple.com (Sign-In and Security → App-Specific Passwords).
- Yahoo and AOL: an app password from the account's security settings (Generate app password).
- Fastmail: an app password from Settings → Privacy & Security.

Setting up the OAuth app (once, for signing in with Google or Microsoft):

- Google: in Google Cloud Console (https://console.cloud.google.com), create a project; under APIs & Services → OAuth consent screen, choose External, add the user's address as a test user, then publish it (In production), or Google ends the sign-in after 7 days; Google shows an "unverified app" warning that the user can pass, since it's their own app. Under Credentials → Create credentials → OAuth client ID, choose Web application and add the redirect URI the dialog shows (the web UI's https address, and `http://localhost:8765/app/oauth` for the terminal app). Copy the client ID and secret.
- Microsoft (Outlook.com, Hotmail, Microsoft 365): in Microsoft Entra (https://entra.microsoft.com) → App registrations → New registration, choose accounts in any organizational directory and personal Microsoft accounts, and add the redirect URI the dialog shows under the Web platform. Under Certificates & secrets, create a client secret and copy its value; copy the Application (client) ID too. A work account's administrator may have to allow IMAP and SMTP sign-in for the organization.

## Using the assistant from another computer (pairing a browser)

Every browser has to be paired once, including one on the same machine; only the terminal app on the host is trusted without it. Opening the web UI in a browser that isn't paired shows a "Pair this browser" page.

1. Create a code on a device that already uses the assistant: `/devices` → Pair a browser in the terminal app, or Settings → Devices → Pair a browser in a paired browser. The first code has to come from the terminal app on the host (directly or over SSH).
2. In the new browser, open the web UI, enter the code (it works once, for 10 minutes) and a name for the device, and press Pair.

Paired devices are listed in `/devices` and in Settings → Devices in the web UI, with where and when they were last used. Revoke one there (or Log out for the current browser); it then needs a new code. Too many wrong codes from one address are blocked for a few minutes.

## Telegram

Telegram is a plugin. If it isn't installed, offer it with offer_plugin (in the terminal app or web UI the install opens right in the chat); otherwise the user installs it from terminal app `/plugins` or web UI Settings → Plugins, picking **telegram**.

1. In Telegram, open @BotFather and send `/newbot`.
2. Choose a name, then a username ending in `bot`.
3. BotFather replies with a token like `123456789:AAH…`. Paste it into the **Bot token** field when installing. Someone who had Telegram set up before it was a plugin can leave the field empty: the saved token and paired accounts are kept.
4. Open the Telegram plugin: terminal app `/plugins`, web UI Settings → Plugins, then telegram. Its setup shows the bot's name and a pairing code. Open the bot in Telegram (t.me/<bot username>), press Start, and send the code within 10 minutes. **New pairing code** makes another, to pair a second account. Only paired accounts can talk to the assistant.

To change the token, remove the plugin in Plugins and install it again (choose to keep its data, so paired accounts stay).

With a chat channel connected, a scheduled job that needs approval (for example a risky command, or an email to someone not on the allowlist) sends the request there with Approve and Reject buttons, and waits up to an hour for the answer before going on without it. Without one, such actions are denied and the job shows "needs attention".

## Web search

Terminal app: `/websearch`. Web UI: Settings → General → Web search (or `/websearch` in the web chat).

Without a key, `web_search` uses public engines and then free search services (Exa, Parallel, Keenable). Both can block or limit automated searches, so a search can fail. A Brave Search API key makes it reliable:

1. Open https://brave.com/search/api/ and sign up for the free plan.
2. In the dashboard, open **API Keys** and copy the key.
3. Paste it into the key field and save. It's checked with one search first.

With a key, searches use Brave, and the public engines and free services when Brave fails. **Remove key** goes back to those.

## Slack

Slack is a plugin. If it isn't installed, offer it with offer_plugin (in the terminal app or web UI the install opens right in the chat); otherwise the user installs it from terminal app `/plugins` or web UI Settings → Plugins, picking **slack**. The install asks for three tokens from a Slack app:

1. Open https://api.slack.com/apps, choose **Create New App → From a manifest**, and pick the workspace.
2. Paste the app manifest from https://github.com/lo9i/lo9i-assistant-extras/blob/main/mcp/slack/manifest.json (the App token field's help link opens it). Then choose **Next → Create**.
3. In **Basic Information → App-Level Tokens**, choose **Generate Token and Scopes**, add the scope `connections:write`, and generate. Copy the token that starts with `xapp-`.
4. In **OAuth & Permissions**, choose **Install to** the workspace, then **Allow**. The same page then shows the **Bot User OAuth Token** (`xoxb-`) and the **User OAuth Token** (`xoxp-`).
5. Paste the three tokens into the install fields and install. Someone who had Slack set up before it was a plugin can leave them empty: the saved tokens are kept.
6. The Slack plugin (terminal app `/plugins`, web UI Settings → Plugins, then slack) shows the workspace and owner once it connects. In Slack, open the app under **Apps** in the sidebar and send it a message. Only the person who installed the app can talk to the assistant.

The plugin also gives the assistant tools to search, read and post in the workspace as the user (posting always asks first); turn them on or off in MCP servers like any other server's tools. The bot's name in Slack is set when the app is created; its setup in Plugins also shows a manifest named after the assistant to copy.

## MCP servers (tools from other apps)

Terminal app: `/mcp`. Web UI: Settings → MCP servers.

1. Choose **Add**, give the server a short lowercase name (for example `github`), and pick how it runs:
   - **Local command**: the command that starts it, exactly as its documentation gives it (for example `npx -y @modelcontextprotocol/server-github`). Keys it needs go in **Env**, one `KEY=value` per line.
   - **Remote URL**: the server's URL. Keys it needs go in **Headers**, one `Name: value` per line (for example `Authorization: Bearer <token>`).
2. Choose **Look at tools**. The assistant connects once and lists the server's tools, all checked. Uncheck the ones the assistant shouldn't get, then choose **Add**. A remote server that signs in through a browser (OAuth) says it asks to sign in instead: choose **Add**, then step 4.
3. The tools are available from the user's next message.
4. Signing in: the server's status says it needs you to sign in, with a **Sign in** button. It opens the server's sign-in page in a browser; after signing in, the browser comes back to the assistant and the server connects. In the terminal app the browser comes back to the assistant's web UI on its own computer (`http://localhost:8765/app/oauth`); when the browser is on another computer (the terminal app over SSH), paste the address the browser ended on and choose **Finish**. Nothing needs registering: the assistant registers itself with the server. When a sign-in stops working (it expired or was revoked), the server asks to sign in again.

Keys are typed only in that dialog, never in the chat. A server is not trusted unless **Trusted** is checked: its tools that aren't marked read-only then ask for approval first, and scheduled jobs can't use them. The same screen shows whether each server is connected, and has **Save tools** (after changing the checked tools), **Trust**, **Turn off**, **Secrets** (replace the env values or headers) and **Remove**.

## Installing plugins (MCP servers and skills)

Plugins come from the assistant's own extras (https://github.com/lo9i/lo9i-assistant-extras); there's no other source to choose.

Web UI: Settings → Plugins. Terminal app: `/plugins`. Both list them, with a search, each installed or not, with **Install**, **Remove**, and **Update** when the extras have a newer version. **Install** installs at once, or first asks for the values a server needs (a user name, a password, a token); secret ones are typed only there, never in the chat. Everything is available from the user's next message. You can also offer one with offer_plugin when the user asks for what it does: in the terminal app or web UI the same install opens in the chat. Once the user installs it, offer_plugin says whether its tools are ready; when they are, they're yours in the same reply, so carry on with what the user asked instead of asking them to write again. A plugin with a setup (an email plugin's accounts, a channel's pairing) goes on to it right after; open it again in the chat with open_plugin_setup instead of sending the user to Plugins. Installed skills are listed in `/skills` in the terminal app and Settings → Skills in the web UI, to read, edit, update or delete.

What's installed runs on the computer the assistant runs on. Installed servers are untrusted by default unless the extras say otherwise: their tools that aren't read-only ask for approval. **Update** downloads one again: a skill's local changes are replaced; a server keeps its values, trust and tool choices, and its data. A server can come with a page (for example Expenses): it shows up in the web UI's sidebar, for paired browsers only; the terminal app and chats can't show it. Only the user installs; you can offer, they approve. When you save or delete a skill yourself, the user approves it first.

## Audio (voice messages and spoken replies)

Terminal app: `/audio`. Web UI: Settings → Audio (or `/audio` in the web chat). Both show the same settings; the microphone choice and the Try button for voices are only in the web UI.

- Speech to text: choose the model (bigger is more accurate and slower; a new model downloads with the next voice message), the transcription (Accurate weighs 5 candidate sentences; Fast takes the likeliest word each time and is about twice as fast, slightly worse on noisy audio), and the languages voice messages are detected as, then Save. On a slow computer, Fast with `tiny` or `base` answers much sooner.
- Spoken replies: Off, When I send a voice message, or Always. Choose a voice (each speaks one language) and press Try to hear it. The first spoken reply downloads the voice model (about 115 MB). Replies are spoken in the web chat and sent as Telegram voice notes, not in Slack.
- Microphone: the input this browser records with. Press the microphone button in the web chat box to record a voice message; it's sent when you press send. Recording needs the web UI on localhost or HTTPS.

## Start at boot

Terminal app: `/startup`. Web UI: Settings → General → Start at boot. Afterwards the assistant runs from the moment the computer starts, so scheduled jobs and Telegram work without anyone logged in. A sleeping or powered-off computer runs nothing.

- macOS: turning it on asks for the administrator password once.
- Linux: it installs a systemd user service, `lo9i-assistant`. To start it at boot without anyone logging in, lingering must be on; the screen says when it's off, and then an administrator runs `sudo loginctl enable-linger <user>` on that computer once. Its log: `journalctl --user -u lo9i-assistant -f`.

## The assistant's name

Terminal app: `/name <name>`. Web UI: Settings → General → Assistant → Name. Or the user can just ask you to change it. The Telegram bot's display name follows it.
