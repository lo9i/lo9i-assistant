// What the Ask card of a plugin's page shows (ui/pages/AskPanel.svelte): the page's conversation, its replies as
// they're written, and what it waits for, answered there. Questions go through /pages/<plugin>/questions, never the inbox.
import type { DaemonClient } from "./api/client";
import { isAbort } from "./api/errors";
import type { ApprovalRequired, Decision, RunAnnounced } from "./api/types";
import { addNotice, addUser, apply, empty, endRun, fromHistory, type Transcript } from "./chat/transcript";
import { t } from "./i18n.svelte";
import { describe } from "./notices";

type Client = Pick<DaemonClient, "pageQuestions" | "conversations" | "followRunBatches">;
type Run = Pick<RunAnnounced, "run_id" | "text" | "notice">;

export class AskExchange {
  threadId = $state<string | null>(null);
  transcript = $state.raw<Transcript>(empty);
  /** A reply is on its way. */
  busy = $state(false);
  problem = $state("");
  // What the run stopped for, and the answers given so far: it goes on once each has one.
  private pending = $state.raw<ApprovalRequired[]>([]);
  private decisions = $state.raw<Record<string, Decision>>({});
  /** What it asks the user now. */
  readonly asked = $derived(this.pending.find((p) => !(p.interrupt_id in this.decisions)));

  // The work on screen; starting another stops showing it.
  private showing = new AbortController();
  // The runs shown, so an event about one of them doesn't show it again.
  private readonly shown = new Set<string>();

  constructor(
    private readonly client: Client,
    private readonly plugin: string,
  ) {}

  /** Shows the page's conversation as it is: its messages, a reply still running there, or what it waits for. */
  async load(): Promise<void> {
    await this.show(async (signal) => {
      const threadId = await this.client.pageQuestions.conversation(this.plugin);
      if (signal.aborted) return;
      this.threadId = threadId;
      if (!threadId) return this.clear();
      const { messages, runs } = await this.client.conversations.live(threadId);
      if (signal.aborted) return;
      this.transcript = fromHistory(messages);
      for (const run of runs) {
        this.started(run);
        await this.follow(run.run_id, signal);
      }
      const waiting = await this.client.conversations.approvals(threadId);
      if (!signal.aborted) this.wait(waiting);
    });
  }

  /** A run started or ended somewhere (a `run` or `run_finished` event): one of this conversation not shown here, such
   * as one written in Chat, is shown. One that comes while another shows is once it ends. */
  heard(run: Pick<RunAnnounced, "run_id" | "thread_id">): void {
    if (run.thread_id === this.threadId && !this.busy && !this.shown.has(run.run_id)) void this.load();
  }

  /** Asks `text`, with `files` and what the page shows (`context`); while the run waits for an answer, it takes that one's place, as
   * any message there. `asked` hears the conversation once it's there. False when it couldn't be sent. */
  async send(text: string, files: File[], context: () => Promise<string>, asked: (threadId: string) => void): Promise<boolean> {
    if ((!text && files.length === 0) || this.busy) return false;
    const [before, waiting] = [this.transcript, this.pending];
    let sent = false;
    await this.show(async (signal) => {
      this.wait([]);
      this.transcript = addUser(
        this.transcript,
        text,
        files.map((f) => f.name),
      );
      const { thread_id, run_id } = await this.client.pageQuestions.ask(this.plugin, text, files, await context());
      sent = true;
      this.threadId = thread_id;
      await this.follow(run_id, signal, () => asked(thread_id));
    });
    if (!sent) {
      this.transcript = before;
      this.wait(waiting);
    }
    return sent;
  }

  /** The user's answer to what's asked; the run goes on once nothing else waits for one. */
  async decide(id: string, decision: Decision): Promise<void> {
    this.decisions = { ...this.decisions, [id]: decision };
    const [threadId, waiting, given] = [this.threadId, this.pending, this.decisions];
    if (this.asked || !threadId) return;
    let sent = false;
    await this.show(async (signal) => {
      this.wait([]);
      // It may have been answered in the conversation meanwhile.
      const still = new Set((await this.client.conversations.approvals(threadId)).map((a) => a.interrupt_id));
      if (!waiting.every((w) => still.has(w.interrupt_id))) {
        sent = true;
        this.problem = t("askCard.answeredElsewhere");
        return;
      }
      const { run_id } = await this.client.pageQuestions.answer(threadId, given);
      sent = true;
      await this.follow(run_id, signal);
    });
    // Asked again, with why.
    if (!sent) this.wait(waiting);
  }

  /** The next question starts a new conversation; this one stays in the list. */
  async startNew(): Promise<void> {
    await this.show(async () => {
      await this.client.pageQuestions.startNew(this.plugin);
      this.threadId = null;
      this.clear();
    });
  }

  close(): void {
    this.showing.abort();
  }

  /** Does `work` in place of what was being shown; what fails is said under the exchange. */
  private async show(work: (signal: AbortSignal) => Promise<void>): Promise<void> {
    this.showing.abort();
    const showing = (this.showing = new AbortController());
    this.busy = true;
    this.problem = "";
    try {
      await work(showing.signal);
    } catch (e) {
      if (!showing.signal.aborted && !isAbort(e)) this.problem = describe(e);
    } finally {
      if (!showing.signal.aborted) {
        this.transcript = endRun(this.transcript);
        this.busy = false;
      }
    }
  }

  /** What a run started elsewhere answers. */
  private started(run: Run): void {
    if (run.text) this.transcript = addUser(this.transcript, run.text, []);
    if (run.notice) this.transcript = addNotice(this.transcript, run.notice);
  }

  /** Shows the run's events until it ends, and then what it stopped for. `first` is called at its first ones: a new
   * conversation can be opened from then on. */
  private async follow(runId: string, signal: AbortSignal, first?: () => void): Promise<void> {
    this.shown.add(runId);
    const waiting: ApprovalRequired[] = [];
    for await (const batch of this.client.followRunBatches(runId, signal)) {
      first?.();
      first = undefined;
      for (const event of batch) {
        if (event.type === "ApprovalRequired") waiting.push(event);
        else this.transcript = apply(this.transcript, event);
      }
    }
    if (!signal.aborted) this.wait(waiting);
  }

  private wait(waiting: ApprovalRequired[]): void {
    this.pending = waiting;
    this.decisions = {};
  }

  private clear(): void {
    this.transcript = empty;
    this.wait([]);
  }
}
