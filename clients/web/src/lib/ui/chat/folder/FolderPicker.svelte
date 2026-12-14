<script lang="ts">
  import { untrack } from "svelte";
  import type { FolderEntry } from "$lib/api/types";
  import { ChangeMarks } from "$lib/chat/folderChanges";
  import { FolderTree } from "$lib/chat/folderTree.svelte";
  import { useDaemon } from "$lib/daemon.svelte";
  import { fullPath, homeShown, inHome, opening } from "$lib/folderPick";
  import { t } from "$lib/i18n.svelte";
  import Modal from "../../Modal.svelte";
  import FolderLevel from "./FolderLevel.svelte";

  // A folder a plugin's page asks for (routes/pages/[name]), picked in the home folder's tree, the one the folder
  // panel shows beside a conversation (GET /folders/home), with only its folders and no hidden ones. It opens on
  // `start` (~/projects) when it's there, picked, and answers with the folder's full path, or null when cancelled.
  type Props = { title: string; start: string | null; onpick: (folder: string | null) => void };
  let { title, start, onpick }: Props = $props();
  const { client, notices } = useDaemon();
  const tree = new FolderTree((path) => client.folders.home(path));
  const marks = new ChangeMarks([]);
  // The home folder's full path, which the tree's paths are relative to.
  let home = $state<string | null>(null);
  let picked = $state("");

  const shows = (entry: FolderEntry): boolean => entry.folder && !entry.deleted && !entry.name.startsWith(".");

  $effect(() => {
    untrack(() => void open());
  });

  async function open(): Promise<void> {
    try {
      home = (await client.conversations.agentFolders()).home;
    } catch (e) {
      notices.report(e);
      return onpick(null);
    }
    await tree.refresh();
    picked = await openDownTo(inHome(start, home));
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
  const choose = () => home !== null && onpick(fullPath(home, picked));
</script>

<Modal {title} description={home === null ? t("common.loading") : homeShown(picked)} onclose={cancel}>
  <div class="tree">
    {#if home !== null}
      <FolderLevel
        path=""
        listings={tree.listings}
        opened={tree.opened}
        {marks}
        {picked}
        ontoggle={(path) => void tree.toggle(path)}
        onpick={(path) => (picked = path)}
        {shows}
        pickFolders
      />
    {/if}
  </div>
  {#snippet footer()}
    <button class="btn btn--ghost" onclick={cancel}>{t("common.cancel")}</button>
    <button class="btn btn--primary" disabled={home === null} onclick={choose}>{t("folders.use")}</button>
  {/snippet}
</Modal>

<style>
  .tree {
    height: min(50vh, 420px);
    overflow-y: auto;
    padding: 4px 0;
    border: 1px solid var(--color-border);
    border-radius: var(--radius-sm);
  }
</style>
