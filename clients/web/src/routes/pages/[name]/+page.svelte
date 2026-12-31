<script lang="ts">
  import { untrack } from "svelte";
  import { afterNavigate, goto } from "$app/navigation";
  import { resolve } from "$app/paths";
  import { page } from "$app/state";
  import FileX from "@lucide/svelte/icons/file-x";
  import { resource, useDaemon } from "$lib/daemon.svelte";
  import { language, t } from "$lib/i18n.svelte";
  import { PageCardsKeeper } from "$lib/pageCards";
  import {
    cardsAsked,
    folderPickAsked,
    folderPicked,
    handToAgentAsked,
    itemSaid,
    openFolderAsked,
    pagesOrigin,
    pageUrl,
    themeMessage,
    ticketBrief,
    unsavedSaid,
    workAsked,
    workStates,
    Press,
    type CardsAsked,
    type FolderAsked,
    type FolderPick,
    type HandToAgent,
    type Ticket,
  } from "$lib/pages";
  import { startIn } from "$lib/workOn";
  import { itemShown } from "$lib/pageItems.svelte";
  import type { WorkingOn } from "$lib/api/client";
  import { pluginLabel } from "$lib/plugins";
  import { theme } from "$lib/theme.svelte";
  import Confirm from "$lib/ui/Confirm.svelte";
  import EmptyState from "$lib/ui/EmptyState.svelte";
  import FolderPicker from "$lib/ui/chat/folder/FolderPicker.svelte";
  import PageAsk from "$lib/ui/pages/PageAsk.svelte";
  import FolderPanel from "$lib/ui/pages/FolderPanel.svelte";
  import WorkOnTicket, { type Answer } from "$lib/ui/pages/WorkOnTicket.svelte";
  import { openConversation } from "$lib/ui/openConversation";
  import UnsavedGuard from "$lib/ui/UnsavedGuard.svelte";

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
  // Going to the place the address names already (its row in the sidebar again) opens it again: the page may show
  // something else since.
  let navigated = "";
  afterNavigate(() => {
    if (path && src === navigated && frame) frame.src = src;
    navigated = src;
  });

  $effect(() => {
    frame?.contentWindow?.postMessage(themeMessage(theme.resolved), pagesOrigin(window.location));
  });

  // What the page asks of the app around it; its Ask card is PageAsk's.
  const { chats, client, notices } = useDaemon();
  const press = new Press();
  function heard(event: MessageEvent): void {
    const active = navigator.userActivation?.isActive ?? false;
    if (press.heard(event, frame?.contentWindow, pagesOrigin(window.location), active)) return;
    const said = unsavedSaid(event, frame?.contentWindow, pagesOrigin(window.location));
    if (said !== null) return void (unsaved = said);
    const item = itemSaid(event, frame?.contentWindow, pagesOrigin(window.location));
    if (item !== undefined) return itemShown.set(name, item);
    const asked = handToAgentAsked(event, frame?.contentWindow, pagesOrigin(window.location));
    if (asked) return void (asked.ticket ? askTicket(asked, asked.ticket) : handToAgent(asked.command, asked.folder));
    const pick = folderPickAsked(event, frame?.contentWindow, pagesOrigin(window.location));
    if (pick) return pickFolder(pick);
    const folder = openFolderAsked(event, frame?.contentWindow, pagesOrigin(window.location));
    if (folder) return openFolder(folder);
    const work = workAsked(event, frame?.contentWindow, pagesOrigin(window.location));
    if (work) void ("open" in work ? openWork(work.open) : tellStates(work.links));
    const cards = cardsAsked(event, frame?.contentWindow, pagesOrigin(window.location));
    if (cards) void ("reset" in cards ? (resetting = cards) : answerCards(cards));
  }

  // The page has changes not saved: going elsewhere in the app asks first. Leaving the app, the browser asks the page.
  let unsaved = $state(false);

  // The folder the page asked to show, in the folder panel over it; another page's closes it. One asked while one is
  // open takes its place, once the user was asked about edits there.
  let opened = $state.raw<FolderAsked | null>(null);
  let folderPanel = $state<FolderPanel>();
  function openFolder(asked: FolderAsked): void {
    if (folderPanel) folderPanel.leave(() => (opened = asked));
    else opened = asked;
  }
  $effect(() => {
    void name;
    opened = null;
  });

  // The page's cards as the user laid them out (docs/page-cards.md): the page asks for them, says each change, and
  // asks to go back to its own layout, which the user is asked about here.
  const keeper = new PageCardsKeeper(client.pageCards);
  let resetting = $state<CardsAsked | null>(null);
  async function answerCards(asked: CardsAsked): Promise<void> {
    try {
      const told = await keeper.answer(name, asked);
      if (told) frame?.contentWindow?.postMessage(told, pagesOrigin(window.location));
    } catch (e) {
      notices.report(e);
    }
  }

  function resetAnswered(yes: boolean): void {
    if (yes && resetting) void answerCards(resetting);
    resetting = null;
  }

  // The page shows how the work on its pull requests goes, and asks again while one runs. One that can't be read is
  // left as it shows: the page asks again.
  async function tellStates(links: string[]): Promise<void> {
    const found = await client.conversations.workStates(links).catch(() => null);
    if (found) frame?.contentWindow?.postMessage(workStates(found), pagesOrigin(window.location));
  }

  async function openWork(link: string): Promise<void> {
    try {
      const working = await client.conversations.workingOn(link);
      if (!working) return notices.notify(t("controller.deleted"), "warning");
      await openConversation(chats, notices, working.threadId);
    } catch (e) {
      notices.report(e);
    }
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
  // Address on a pull request (`feedback`) starts at once, without asking, when the user just pressed it in the page.
  const agents = resource((c) => c.conversations.agents(), ["mcp"]);
  // A pull request's feedback goes on in the conversation that already works on it, if any (`existing`).
  type TicketAsked = HandToAgent & { ticket: Ticket; existing: WorkingOn | null };
  let ticketAsked = $state<TicketAsked | null>(null);
  let looking = false;
  async function askTicket(asked: HandToAgent, ticket: Ticket): Promise<void> {
    if (ticketAsked || looking || handing) return;
    looking = true;
    const pressed = asked.feedback === true && press.take();
    try {
      const existing = asked.feedback && ticket.url ? await client.conversations.workingOn(ticket.url) : null;
      if (pressed) work({ ...asked, ticket, existing }, existing ? "continue" : "new");
      else ticketAsked = { ...asked, ticket, existing };
    } catch (e) {
      notices.report(e);
    } finally {
      looking = false;
    }
  }

  function ticketAnswered(answer: Answer): void {
    const asked = ticketAsked;
    ticketAsked = null;
    if (asked && answer) work(asked, answer);
  }

  function work(asked: TicketAsked, answer: "new" | "continue"): void {
    const brief = ticketBrief(asked.ticket, t, asked.feedback);
    if (asked.feedback && asked.ticket.url) void address(asked, asked.ticket.url, brief, answer === "new");
    else void handToAgent(asked.command, asked.folder, brief);
  }

  // The daemon starts it, one at a time per pull request: while the agent works on it already, its conversation opens
  // and nothing is sent.
  async function address(asked: TicketAsked, link: string, brief: string, fresh: boolean): Promise<void> {
    if (handing) return;
    handing = true;
    try {
      const { threadId } = await client.conversations.askForWork(link, asked.command, asked.folder, brief, fresh);
      await openConversation(chats, notices, threadId);
    } catch (e) {
      notices.report(e);
    } finally {
      handing = false;
    }
  }

  // The page asks for a new conversation handed to a coding agent in a folder (a project's "Work on it"): it opens
  // here, empty, and the agent answers from the user's first message in it; or from `brief`, sent as that message
  // once the user said yes to a ticket.
  let handing = false;
  async function handToAgent(command: string, folder: string, brief = ""): Promise<void> {
    if (handing) return;
    handing = true;
    try {
      const report = (e: unknown) => notices.report(e);
      const to = await startIn(chats, client.conversations, command, folder, { brief, report });
      if (!brief) notices.notify(t("chat.handedTo", { agent: to.name, folder: to.folder, command }));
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
    <iframe bind:this={frame} title={pluginLabel(name)} {src} allow="clipboard-write" onload={() => (unsaved = false)}></iframe>
    {#key name}<PageAsk plugin={name} {frame} />{/key}
    {#key opened}{#if opened}<FolderPanel bind:this={folderPanel} asked={opened} onclose={() => (opened = null)} />{/if}{/key}
  {/if}
</div>

{#if ticketAsked}
  <WorkOnTicket
    ticket={ticketAsked.ticket}
    agent={agents.data?.find((a) => a.command === ticketAsked?.command)?.name ?? ticketAsked.command}
    folder={ticketAsked.folder}
    feedback={ticketAsked.feedback}
    existing={ticketAsked.existing?.title ?? null}
    onanswer={ticketAnswered}
  />
{/if}

{#if resetting}
  <Confirm
    title={t("cards.resetTitle")}
    text={t("cards.resetText", { page: pluginLabel(name) })}
    action={t("prompt.resetAction")}
    onanswer={resetAnswered}
  />
{/if}

<UnsavedGuard {unsaved} name={pluginLabel(name)} unload={false} onleave={() => (unsaved = false)} />

{#if picking}
  <FolderPicker title={t("folders.pickFor", { page: pluginLabel(name) })} start={picking.start} onpick={picked} />
{/if}

<style>
  /* The page fills the space beside the sidebar and lays itself out, like the app's own pages. */
  .frame-shell {
    position: relative;
    height: 100dvh;
    padding-top: 8px;
    box-sizing: border-box;
  }
  .frame-shell > :global(:not(iframe, .layer)) {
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
