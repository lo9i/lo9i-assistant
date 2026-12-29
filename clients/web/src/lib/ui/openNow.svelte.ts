// The conversations listed under Chat (lib/chat/openList.ts), live: in the sidebar, and in the switcher Chat's top bar
// shows on a phone, where the sidebar has no room for them. Call during component setup.
import { goto } from "$app/navigation";
import { resolve } from "$app/paths";
import { openList, type OpenItem } from "$lib/chat/openList";
import { working } from "$lib/chat/subagents";
import { TINTS, tints } from "$lib/chat/tints";
import { external, resource, useDaemon } from "$lib/daemon.svelte";
import { openConversation } from "./openConversation";

export type OpenNow = {
  readonly items: OpenItem[];
  // How many of them wait for the user's answer.
  readonly waiting: number;
  // Each listed conversation's colour while there are colours left (lib/chat/tints.ts).
  tint(threadId: string): string;
  // Shows it: one open here becomes the one shown, another opens beside them.
  show(item: Pick<OpenItem, "key" | "threadId">): Promise<void>;
  close(key: string): void;
};

export const OPEN_PAGE = resolve("/conversations/open");

export function openNow(): OpenNow {
  const { chats, notices } = useDaemon();
  const conversations = resource((c) => c.conversations.list(), ["conversations"]);
  const runs = resource((c) => c.runs.inProgress(), ["run", "run_finished"]);
  const tasks = resource((c) => c.tasks.running(), ["agent_task_progress", "agent_task_reports", "background_ended"]);
  // Every conversation's background subagents: one with any working is listed too.
  const subagents = resource((c) => c.subagents.list(), ["subagents"]);
  const open = external(chats.subscribe, chats.getSnapshot);
  const items = $derived(
    openList(
      open.current,
      conversations.data ?? [],
      [
        ...(runs.data ?? []).map((r) => r.thread_id),
        ...(tasks.data ?? []).map((t) => t.thread_id),
        ...(subagents.data ?? []).filter(working).map((s) => s.thread_id),
      ],
      (subagents.data ?? []).filter((s) => s.status === "waiting").map((s) => s.thread_id),
    ),
  );
  // Closing one never comes to a plugin page's, which isn't listed; an anonymous one that ended (left idle) goes from
  // here too.
  $effect(() => {
    if (!conversations.data) return;
    chats.leaveOut(conversations.data.filter((c) => c.page).map((c) => c.thread_id));
    void chats.closeEnded(conversations.data.map((c) => c.thread_id));
  });
  const tintOf = $derived(tints.for(items.map((e) => e.threadId)));
  return {
    get items() {
      return items;
    },
    get waiting() {
      return items.filter((i) => i.waiting).length;
    },
    tint: (threadId) => tintOf[threadId] ?? TINTS[0],
    async show(item) {
      if (item.key === null) return await openConversation(chats, notices, item.threadId);
      chats.activate(item.key);
      await goto(OPEN_PAGE);
    },
    close: (key) => chats.close(key),
  };
}
