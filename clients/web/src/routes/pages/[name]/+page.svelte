<script lang="ts">
  import { untrack } from "svelte";
  import { goto } from "$app/navigation";
  import { resolve } from "$app/paths";
  import { page } from "$app/state";
  import FileX from "@lucide/svelte/icons/file-x";
  import { conversationToOpen } from "$lib/askCard";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { language, t } from "$lib/i18n.svelte";
  import {
    folderPickAsked,
    folderPicked,
    handToAgentAsked,
    pagesOrigin,
    pageUrl,
    themeMessage,
    ticketBrief,
    type FolderPick,
    type HandToAgent,
    type Ticket,
  } from "$lib/pages";
  import { pluginLabel } from "$lib/plugins";
  import { theme } from "$lib/theme.svelte";
  import EmptyState from "$lib/ui/EmptyState.svelte";
  import FolderPicker from "$lib/ui/chat/folder/FolderPicker.svelte";
  import WorkOnTicket from "$lib/ui/pages/WorkOnTicket.svelte";
  import { openConversation } from "$lib/ui/openConversation";

  const servers = resource((c) => c.mcp.servers(), ["mcp"]);
  const name = $derived(page.params.name ?? "");
  // Where on the page to open it: a Home item's place (`?path=titles/12`).
  const path = $derived(page.url.searchParams.get("path") ?? "");
  const server = $derived(servers.data?.find((s) => s.name === name && s.page));
  // The page is told the app's theme and language in its address. A theme change after goes to it as a message, so
  // the frame isn't loaded again; a language change, rare, loads it again in the new one.
  const src = $derived(
    pageUrl(
      name,
      window.location,
      untrack(() => theme.resolved),
      path,
      language.locale,
    ),
  );
  let frame = $state<HTMLIFrameElement | null>(null);

  $effect(() => {
    frame?.contentWindow?.postMessage(themeMessage(theme.resolved), pagesOrigin(window.location));
  });

  // The page's Ask card (routes/ask-card), the app's own page framed inside it, opens its conversation here.
  const { chats, client, notices } = useDaemon();
  function heard(event: MessageEvent): void {
    const threadId = conversationToOpen(event, window.location.origin);
    if (threadId) return void openConversation(chats, notices, threadId);
    const asked = handToAgentAsked(event, frame?.contentWindow, pagesOrigin(window.location));
    if (asked) return void (asked.ticket ? askTicket(asked) : handToAgent(asked.command, asked.folder));
    const pick = folderPickAsked(event, frame?.contentWindow, pagesOrigin(window.location));
    if (pick) pickFolder(pick);
  }

  // The page asks for a folder (a project's "Add"): the home folder's tree, as the folder panel shows it, opens
  // over it, and only its frame, at the pages' origin, is told what the user picked. One asked while another is
  // open is answered as cancelled.
  let picking = $state<FolderPick | null>(null);
  function pickFolder(asked: FolderPick): void {
    if (picking) return answerPick(asked.id, null);
    picking = asked;
  }

  function picked(folder: string | null): void {
    if (!picking) return;
    answerPick(picking.id, folder);
    picking = null;
  }

  function answerPick(id: string, folder: string | null): void {
    frame?.contentWindow?.postMessage(folderPicked(id, folder), pagesOrigin(window.location));
  }

  // The page asks to work on a ticket (the projects page's tickets): the app asks the user itself, and only a yes
  // hands a new conversation to the agent with the brief it writes from the ticket (lib/pages.ts, ticketBrief).
  const agents = resource((c) => c.conversations.agents(), ["mcp"]);
  let ticketAsked = $state<(HandToAgent & { ticket: Ticket }) | null>(null);
  function askTicket(asked: HandToAgent): void {
    if (!ticketAsked && asked.ticket) ticketAsked = { ...asked, ticket: asked.ticket };
  }

  function ticketAnswered(yes: boolean): void {
    const asked = ticketAsked;
    ticketAsked = null;
    if (yes && asked) void handToAgent(asked.command, asked.folder, ticketBrief(asked.ticket, t));
  }

  // The page asks for a new conversation handed to a coding agent in a folder (a project's "Work on it"): it opens
  // here, empty, and the agent answers from the user's first message in it; or from `brief`, sent as that message
  // once the user said yes to a ticket.
  let handing = false;
  async function handToAgent(command: string, folder: string, brief = ""): Promise<void> {
    if (handing) return;
    handing = true;
    // One the agent can't be handed (not installed, no such folder) is closed and deleted again, empty.
    try {
      const started = await chats.startNew();
      const threadId = started.getSnapshot().threadId;
      try {
        const to = await client.conversations.handTo(threadId, command, folder);
        if (!brief) notices.notify(t("chat.handedTo", { agent: to.name, folder: to.folder, command }));
      } catch (e) {
        await chats.closeChat(started);
        await client.conversations.delete(threadId);
        throw e;
      }
      if (brief) void started.send(brief, []).catch((e: unknown) => notices.report(e));
      await goto(resolve("/conversations/open"));
    } catch (e) {
      notices.report(e);
    } finally {
      handing = false;
    }
  }
</script>

<svelte:window onmessage={heard} />

<!-- Only the page: it has its own title and layout, so no top bar above it. -->
<div class="frame-shell">
  {#if servers.data === undefined}
    <p class="text-meta">{servers.error ?? t("common.loading")}</p>
  {:else if !server}
    <EmptyState icon={FileX} title={t("pagesPage.none")} text={t("pagesPage.noneHint", { name })} />
  {:else if !server.enabled}
    <EmptyState icon={FileX} title={t("pagesPage.off")} text={t("pagesPage.offHint", { name })} />
  {:else}
    <!-- The page's own origin (daemon/pages.py): it can't reach the web app or its API. -->
    <iframe bind:this={frame} title={pluginLabel(name)} {src}></iframe>
  {/if}
</div>

{#if ticketAsked}
  <WorkOnTicket
    ticket={ticketAsked.ticket}
    agent={agents.data?.find((a) => a.command === ticketAsked?.command)?.name ?? ticketAsked.command}
    folder={ticketAsked.folder}
    onanswer={ticketAnswered}
  />
{/if}

{#if picking}
  <FolderPicker title={t("folders.pickFor", { page: pluginLabel(name) })} start={picking.start} onpick={picked} />
{/if}

<style>
  /* The page fills the space beside the sidebar and lays itself out, like the app's own pages. */
  .frame-shell {
    height: 100dvh;
    padding-top: 8px;
    box-sizing: border-box;
  }
  .frame-shell > :global(:not(iframe)) {
    max-width: 1600px;
    margin: 0 auto;
    padding: 16px;
  }
  /* No border and no background: a page that leaves its own background out shows the app's through it,
     so it reads as part of the app rather than a page set into it. */
  iframe {
    display: block;
    width: 100%;
    height: 100%;
    border: 0;
    background: transparent;
  }
</style>
