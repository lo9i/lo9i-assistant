<script lang="ts">
  import { tick } from "svelte";
  import type { FolderEntry } from "$lib/api/types";
  import type { ChangeMarks } from "$lib/chat/folderChanges";
  import type { FolderTree } from "$lib/chat/folderTree.svelte";
  import { TypeAhead, arrowMove, shownEntries, typedKey, type TreeMove } from "$lib/chat/treeKeys";
  import FolderLevel from "./FolderLevel.svelte";

  // A folder tree moved through from the keyboard as Finder's is (lib/chat/treeKeys.ts): the folder panel's
  // (HandedFolder.svelte) and the folder picker's (FolderPicker.svelte). Arrow keys, Home, End and Enter move the
  // cursor, open and close folders and open a file (`onpick`); letters typed jump to a name shown starting with them.
  // The cursor is the row the keyboard is on, apart from what's picked; `oncursor` hears each move the keys make.
  // `onkey` takes a key first (the panel's clipboard shortcuts), answering whether it did.
  const MOVE_KEYS = new Set(["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "Enter"]);

  type Props = {
    tree: FolderTree;
    marks: ChangeMarks;
    picked: string | null;
    onpick: (path: string) => void;
    shows?: (entry: FolderEntry) => boolean;
    pickFolders?: boolean;
    oncopy?: (path: string) => void;
    copied?: string | null;
    cursor?: string | null;
    oncursor?: (path: string) => void;
    onkey?: (event: KeyboardEvent) => boolean;
  };
  let {
    tree,
    marks,
    picked,
    onpick,
    shows,
    pickFolders = false,
    oncopy,
    copied = null,
    cursor = $bindable(null),
    oncursor,
    onkey,
  }: Props = $props();
  let element = $state<HTMLElement>();
  const typeAhead = new TypeAhead();
  // While a row is focused from here: focusing it doesn't move the cursor, which is already where it should be.
  let focusing = false;

  function keyed(event: KeyboardEvent): void {
    if (!(event.target instanceof HTMLElement) || !event.target.closest("[data-path]")) return;
    if (onkey?.(event)) return;
    const entries = shownEntries(tree.listings, tree.opened, shows);
    if (typedKey(event)) {
      event.preventDefault();
      const found = typeAhead.next(event.key, entries, cursor);
      if (found !== null) void moveTo(found);
    } else if (MOVE_KEYS.has(event.key)) {
      // Taken even when it moves nothing, so Enter doesn't also press the row.
      event.preventDefault();
      const move = arrowMove(event.key, entries, cursor, tree.opened);
      if (move) void apply(move);
    }
  }

  async function apply(move: TreeMove): Promise<void> {
    if (move.kind === "file") return onpick(move.path);
    if (move.kind === "cursor") return moveTo(move.path);
    if (!!tree.opened[move.path] !== (move.kind === "open")) await tree.toggle(move.path);
  }

  async function moveTo(path: string): Promise<void> {
    oncursor?.(path);
    await focusRow(path);
  }

  /** Puts the cursor on `path`, its row focused and scrolled into view; with null, focuses the first row without
   * a cursor, so typing reaches the tree before any key moved it. */
  export async function focusRow(path: string | null): Promise<void> {
    cursor = path;
    await tick();
    const rows = element ? [...element.querySelectorAll<HTMLElement>("[data-path]")] : [];
    const row = path === null ? rows[0] : rows.find((r) => r.dataset.path === path);
    focusing = true;
    row?.focus({ preventScroll: true });
    focusing = false;
    row?.scrollIntoView({ block: "nearest" });
  }

  /** A row clicked or tabbed to takes the cursor. */
  function reached(event: Event): void {
    if (focusing) return;
    const row = event.target instanceof HTMLElement ? event.target.closest<HTMLElement>("[data-path]") : null;
    if (row?.dataset.path !== undefined) cursor = row.dataset.path;
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions: the keys reach it from the tree's focused row -->
<div class="keyed" bind:this={element} onkeydown={keyed} onfocusin={reached} onclick={reached}>
  <FolderLevel
    path=""
    listings={tree.listings}
    opened={tree.opened}
    {marks}
    {picked}
    ontoggle={(path) => void tree.toggle(path)}
    {onpick}
    {shows}
    {pickFolders}
    {oncopy}
    {copied}
    {cursor}
  />
</div>

<style>
  /* Only where the keys are heard: the tree's own box (its scrolling, its border) is the panel's. */
  .keyed {
    display: contents;
  }
</style>
