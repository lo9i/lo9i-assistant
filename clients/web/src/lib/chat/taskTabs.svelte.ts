// The tab picked in each conversation's panel of coding tasks (ui/chat/tasks/), while the app is open: a new session
// picks itself, and the newest shows until the user picks another.
class TaskTabs {
  #picked = $state<Record<string, string>>({});
  // The call to bring into view in a session's work (a subagent its agent sent off, picked in the subagents' panel):
  // each ask a new `seq`, so asking for the same call again scrolls to it again.
  #asked = 0;
  #reveal = $state<{ threadId: string; sessionId: string; callId: string; seq: number } | null>(null);

  get(threadId: string): string | undefined {
    return this.#picked[threadId];
  }

  pick(threadId: string, sessionId: string): void {
    this.#picked[threadId] = sessionId;
    // A session the user picks again opens where they leave it, not at a call asked for before.
    this.#reveal = null;
  }

  /** Picks the session and asks its work to open the call and scroll to it. */
  reveal(threadId: string, sessionId: string, callId: string): void {
    this.pick(threadId, sessionId);
    this.#reveal = { threadId, sessionId, callId, seq: ++this.#asked };
  }

  /** The call asked to be brought into view in that session's work, if any. */
  revealed(threadId: string, sessionId: string): { callId: string; seq: number } | undefined {
    const reveal = this.#reveal;
    return reveal?.threadId === threadId && reveal.sessionId === sessionId ? reveal : undefined;
  }
}

export const taskTabs = new TaskTabs();
