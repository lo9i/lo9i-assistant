<script lang="ts">
  import Folder from "@lucide/svelte/icons/folder";
  import { tick, untrack } from "svelte";
  import type { AgentFolders, FolderEntry } from "$lib/api/types";
  import { ChangeMarks } from "$lib/chat/folderChanges";
  import { FolderTree } from "$lib/chat/folderTree.svelte";
  import { useDaemon } from "$lib/daemon.svelte";
  import { folderName, fullPath, homeShown, inHome, onPath, opening } from "$lib/folderPick";
  import { t } from "$lib/i18n.svelte";
  import Modal from "../../Modal.svelte";
  import KeyedTree from "./KeyedTree.svelte";

  // lo9i's one folder picker: the home folder's tree, the one the folder panel shows beside a conversation
  // (GET /folders/home), with only its folders and no hidden ones but those on the way to `start`. It opens on
  // `start` (a full path or ~/…) when it's there, picked, and answers with the folder's full path, or null when
  // cancelled. A plugin's page asks for it (routes/pages/[name]); /claude alone (ChatPanel) shows the agents'
  // workspace and the folders used before as quick choices above the tree (`quick`), opening on the workspace
  // unless given another. The tree takes the keyboard as soon as it shows (KeyedTree.svelte), the cursor on the folder
  // it opens on: moving it picks the folder it's on, and Enter opens one.
  type Props = { title: string; start: string | null; quick?: boolean; onpick: (folder: string | null) => void };
  let { title, start, quick = false, onpick }: Props = $props();
  const { client, notices } = useDaemon();
  // Hidden folders too: `shows` leaves them out itself but for the way down to the folder it starts on.
  const tree = new FolderTree((path) => client.folders.home().contents(path, true));
  const marks = new ChangeMarks([]);
  // The workspace, the folders used before and the home folder's full path, which the tree's paths are relative to.
  let folders = $state<AgentFolders | null>(null);
  let picked = $state("");
  let startPath = $state("");
  let keys = $state<KeyedTree>();
  const quickChoices = $derived(quick && folders ? [folders.workspace, ...folders.recent] : []);

  const shows = (entry: FolderEntry): boolean =>
    entry.folder && !entry.deleted && (!entry.name.startsWith(".") || onPath(entry.path, startPath));

  $effect(() => {
    untrack(() => void open());
  });

  async function open(): Promise<void> {
    try {
      folders = await client.conversations.agentFolders();
    } catch (e) {
      notices.report(e);
      return onpick(null);
    }
    startPath = inHome(start ?? (quick ? folders.workspace : null), folders.home);
    await tree.refresh();
    picked = await openDownTo(startPath);
    await tick();
    await keys?.focusRow(picked || null);
  }

  /** Opens each folder down to `path`, as far as they're there; the deepest one opened. */
  async function openDownTo(path: string): Promise<string> {
    let reached = "";
    for (const folder of opening(path)) {
      if (!listed(reached, folder)) break;
      await tree.toggle(folder);
      reached = folder;
    }
    return reached;
  }

  function listed(parent: string, path: string): boolean {
    const listing = tree.listings[parent];
    return !!listing && "contents" in listing && listing.contents.entries.some((e) => e.folder && e.path === path);
  }

  const cancel = () => onpick(null);
  const choose = () => folders !== null && onpick(fullPath(folders.home, picked));
</script>

<Modal {title} description={folders === null ? t("common.loading") : homeShown(picked)} onclose={cancel}>
  {#if quickChoices.length}
    <div class="quick">
      {#each quickChoices as path, i (path)}
        <button class="btn btn--neutral btn--sm" title={path} onclick={() => onpick(path)}>
          <Folder size={14} />{i === 0 ? t("folders.workspace") : folderName(path)}
        </button>
      {/each}
    </div>
  {/if}
  <div class="tree">
    {#if folders !== null}
      <KeyedTree
        bind:this={keys}
        {tree}
        {marks}
        {picked}
        onpick={(path) => (picked = path)}
        oncursor={(path) => (picked = path)}
        {shows}
        pickFolders
      />
    {/if}
  </div>
  {#snippet footer()}
    <button class="btn btn--ghost" onclick={cancel}>{t("common.cancel")}</button>
    <button class="btn btn--primary" disabled={folders === null} onclick={choose}>{t("folders.use")}</button>
  {/snippet}
</Modal>

<style>
  .quick {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 10px;
  }
  .quick .btn {
    gap: 6px;
    max-width: 100%;
  }
  .tree {
    height: min(50vh, 420px);
    overflow-y: auto;
    padding: 4px 0;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
  }
</style>
