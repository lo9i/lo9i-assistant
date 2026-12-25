// The call to bring into view in a coding session's work (ui/chat/tasks/TaskSessionView.svelte): a subagent its agent
// sent off, picked in the conversation's side panel or on the Subagents page. Each ask is a new `seq`, so asking for
// the same call again scrolls to it again.
class RevealedCall {
  #asked = 0;
  #call = $state<{ threadId: string; sessionId: string; callId: string; seq: number } | null>(null);

  /** Asks the session's work to open the call and scroll to it. */
  ask(threadId: string, sessionId: string, callId: string): void {
    this.#call = { threadId, sessionId, callId, seq: ++this.#asked };
  }

  /** The user opens a session itself: it shows from its end, not at a call asked for before. */
  clear(): void {
    this.#call = null;
  }

  /** The call asked to be brought into view in that session's work, if any. */
  of(threadId: string, sessionId: string): { callId: string; seq: number } | undefined {
    const call = this.#call;
    return call?.threadId === threadId && call.sessionId === sessionId ? call : undefined;
  }
}

export const revealedCall = new RevealedCall();
