import type { ConversationsGroup } from "./api/client";
import type { Handoff } from "./api/types";
import type { ChatController } from "./chat/controller";
import type { OpenChats } from "./chat/openChats";

type Chats = { show: OpenChats["show"]; find(threadId: string): Pick<ChatController, "queue"> | null };

/** Goes on in `threadId` with `brief`, shown in Chat: handed to the agent `command` in `folder` when it isn't with that
 * agent any more (one that is keeps its folder), and sent once nothing runs there. False when the conversation is gone. */
export async function goOnIn(
  chats: Chats,
  conversations: Pick<ConversationsGroup, "agent" | "handTo">,
  threadId: string,
  command: string,
  folder: string,
  brief: string,
): Promise<boolean> {
  if ((await chats.show(threadId)) !== "shown") return false;
  const handed = await conversations.agent(threadId);
  if (handed?.command !== command) await conversations.handTo(threadId, command, folder);
  chats.find(threadId)?.queue(brief, []);
  return true;
}

type NewChats = {
  startNew(): Promise<Pick<ChatController, "getSnapshot" | "send">>;
  closeChat(chat: Pick<ChatController, "getSnapshot" | "send">): Promise<unknown>;
};

/** Starts a new conversation handed to the agent `command` in `folder`, shown in Chat, and sends it `brief` when given.
 * `link`, what it works on, is kept with it, to go on in it (`goOnIn`). One the agent can't be handed (not installed, no
 * such folder) is closed and deleted again, empty, and the error thrown; a brief that fails to send goes to `report`. */
export async function startIn<C extends NewChats>(
  chats: C,
  conversations: Pick<ConversationsGroup, "handTo" | "delete" | "keepWorkingOn">,
  command: string,
  folder: string,
  { brief = "", link = "", report }: { brief?: string; link?: string; report: (error: unknown) => void },
): Promise<Handoff> {
  const started = await chats.startNew();
  const { threadId } = started.getSnapshot();
  let handoff: Handoff;
  try {
    handoff = await conversations.handTo(threadId, command, folder);
  } catch (e) {
    await chats.closeChat(started);
    await conversations.delete(threadId);
    throw e;
  }
  if (link) await conversations.keepWorkingOn(link, threadId);
  if (brief) void started.send(brief, []).catch(report);
  return handoff;
}
