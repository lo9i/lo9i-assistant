// What shows a folder an agent works in follows its work: each step it reports and its end read it again.
import type { useDaemon } from "$lib/daemon.svelte";

const REFRESH_MS = 1000;

/** Calls `read` after what the agent of the conversation does, at most once every REFRESH_MS, so a burst of steps reads
 * once. Returns what stops it. */
export function followWork(hub: Pick<ReturnType<typeof useDaemon>["hub"], "on">, threadId: string, read: () => void): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const stop = hub.on(["agent_task_progress", "agent_finished"], (data: Record<string, unknown>) => {
    if (data.thread_id !== threadId || timer) return;
    timer = setTimeout(() => {
      timer = undefined;
      read();
    }, REFRESH_MS);
  });
  return () => {
    stop();
    clearTimeout(timer);
  };
}
