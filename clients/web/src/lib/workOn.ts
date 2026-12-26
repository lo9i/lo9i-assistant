import type { ConversationsGroup } from "./api/client";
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
