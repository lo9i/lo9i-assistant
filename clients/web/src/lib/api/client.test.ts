import { describe, expect, it, vi } from "vitest";
import {
  ConversationsGroup,
  FilesGroup,
  FoldersGroup,
  JobsGroup,
  NotificationsGroup,
  SettingsCardsGroup,
  SystemGroup,
  UsageGroup,
} from "./client";
import { ApiError } from "./errors";
import type { Transport } from "./transport";

function recording(): { transport: Transport; request: ReturnType<typeof vi.fn> } {
  const request = vi.fn().mockResolvedValue({ ok: true });
  return { transport: { clientId: "c", request, blob: vi.fn(), stream: vi.fn() }, request };
}

describe("ConversationsGroup.messageAgent", () => {
  it("sends the text and each file as a form, as a chat message is sent", async () => {
    const { transport, request } = recording();
    const shot = new File(["png"], "shot.png", { type: "image/png" });
    await new ConversationsGroup(transport).messageAgent("t 1", "see this", [shot]);
    const [method, path, form] = request.mock.calls[0] as [string, string, FormData];
    expect([method, path]).toEqual(["POST", "/conversations/t%201/agent/messages"]);
    expect(form.get("text")).toBe("see this");
    expect((form.getAll("files") as File[]).map((f) => f.name)).toEqual(["shot.png"]);
  });

  it("sends files alone", async () => {
    const { transport, request } = recording();
    await new ConversationsGroup(transport).messageAgent("t", "", [new File(["x"], "a.txt")]);
    const form = request.mock.calls[0][2] as FormData;
    expect(form.get("text")).toBe("");
    expect(form.getAll("files")).toHaveLength(1);
  });
});

describe("ConversationsGroup.page", () => {
  it("asks for a page of the conversations to read, with the search as it was typed", async () => {
    const { transport, request } = recording();
    const conversations = new ConversationsGroup(transport);
    await conversations.page("", { offset: 0, limit: 20 });
    await conversations.page("news & co", { offset: 20, limit: 20 });
    expect(request.mock.calls.map((call) => call.slice(0, 2))).toEqual([
      ["GET", "/conversations?chats=true&offset=0&limit=20"],
      ["GET", "/conversations?chats=true&q=news+%26+co&offset=20&limit=20"],
    ]);
  });
});

describe("ConversationsGroup.get", () => {
  it("answers null for one that isn't listed, and any other failure as it is", async () => {
    const { transport, request } = recording();
    const conversations = new ConversationsGroup(transport);
    request.mockResolvedValueOnce({ thread_id: "owner:t 1" });
    expect(await conversations.get("owner:t 1")).toEqual({ thread_id: "owner:t 1" });
    expect(request.mock.calls[0].slice(0, 2)).toEqual(["GET", "/conversations/owner%3At%201"]);
    request.mockRejectedValueOnce(new ApiError(404, "No conversation"));
    expect(await conversations.get("gone")).toBeNull();
    request.mockRejectedValueOnce(new ApiError(500, "Boom"));
    await expect(conversations.get("t")).rejects.toThrow("Boom");
  });
});

describe("ConversationsGroup.toolCall", () => {
  it("asks for the call by its id in its conversation", async () => {
    const { transport, request } = recording();
    await new ConversationsGroup(transport).toolCall("owner:t 1", "toolu/1");
    expect(request.mock.calls[0].slice(0, 2)).toEqual(["GET", "/conversations/owner%3At%201/tool-calls/toolu%2F1"]);
  });
});

describe("FoldersGroup", () => {
  it("reads, saves and deletes by the path in the folder: home, the handed one, or one by its full path", async () => {
    const { transport, request } = recording();
    const folders = new FoldersGroup(transport);
    await folders.home().contents();
    await folders.home().file("my notes/a&b.md");
    await folders.handed("t 1").refresh(["", "src"], true);
    await folders.handed("t 1").delete("src/a.py");
    await folders.at("/Users/me/my app").contents("src", true);
    await folders.at("/Users/me/my app").save("a.py", "x = 1", "v1");
    expect(request.mock.calls).toEqual([
      ["GET", "/folders/home?path="],
      ["GET", "/folders/home/file?path=my%20notes%2Fa%26b.md"],
      ["GET", "/conversations/t%201/agent/folder/refresh?path=&path=src&hidden=true"],
      ["DELETE", "/conversations/t%201/agent/folder/file?path=src%2Fa.py"],
      ["GET", "/folders/at?folder=%2FUsers%2Fme%2Fmy%20app&path=src&hidden=true"],
      ["PUT", "/folders/at/file?folder=%2FUsers%2Fme%2Fmy%20app&path=a.py", { text: "x = 1", version: "v1" }],
    ]);
  });

  it("reads and sets whether files may be deleted", async () => {
    const { transport, request } = recording();
    request.mockResolvedValue({ enabled: true });
    const folders = new FoldersGroup(transport);
    expect(await folders.deleting()).toBe(true);
    expect(await folders.setDeleting(true)).toBe(true);
    expect(request.mock.calls).toEqual([
      ["GET", "/settings/folder-deleting"],
      ["PUT", "/settings/folder-deleting", { enabled: true }],
    ]);
  });
});

describe("SettingsCardsGroup", () => {
  it("reads each tab's layout, saves one and goes back to its own", async () => {
    const { transport, request } = recording();
    const layout = [{ id: "model", columns: 2, collapsed: true }];
    request.mockResolvedValue({ tabs: { model: layout } });
    const cards = new SettingsCardsGroup(transport);
    expect(await cards.layouts()).toEqual({ model: layout });
    await cards.save("model", layout);
    await cards.reset("model");
    expect(request.mock.calls).toEqual([
      ["GET", "/settings/cards"],
      ["PUT", "/settings/cards/model", { cards: layout }],
      ["DELETE", "/settings/cards/model"],
    ]);
  });
});

describe("UsageGroup reports", () => {
  it("asks for the days, and for today from where it starts", async () => {
    const { transport, request } = recording();
    request.mockResolvedValue({});
    const usage = new UsageGroup(transport);
    await usage.report(7);
    await usage.tokens(1, new Date("2026-11-03T03:00:00Z"));
    expect(request.mock.calls).toEqual([
      ["GET", "/usage?days=7"],
      ["GET", "/usage/tokens?days=1&since=2026-11-03T03%3A00%3A00.000Z"],
    ]);
  });
});

describe("UsageGroup spending limits", () => {
  it("reads them and sets them", async () => {
    const { transport, request } = recording();
    request.mockResolvedValue({ limits: { day: 3 }, spent_today: 1.2 });
    const usage = new UsageGroup(transport);
    expect((await usage.spending()).spent_today).toBe(1.2);
    await usage.setLimits({ job_run: null, job_day: null, conversation: 2, day: 3 });
    expect(request.mock.calls).toEqual([
      ["GET", "/settings/spending-limits"],
      ["PUT", "/settings/spending-limits", { job_run: null, job_day: null, conversation: 2, day: 3 }],
    ]);
  });
});

describe("JobsGroup.runReply", () => {
  it("asks for the run by when it started and returns its whole reply", async () => {
    const { transport, request } = recording();
    request.mockResolvedValue({ text: "The whole reply." });
    const text = await new JobsGroup(transport).runReply("daily news", "2026-10-24T09:00:00+00:00");
    expect(request.mock.calls[0].slice(0, 2)).toEqual(["GET", "/jobs/daily%20news/reply?at=2026-10-24T09%3A00%3A00%2B00%3A00"]);
    expect(text).toBe("The whole reply.");
  });
});

describe("SystemGroup's pending ending", () => {
  it("reads it, takes it back, and makes it go ahead now", async () => {
    const { transport, request } = recording();
    const system = new SystemGroup(transport);
    await system.ending();
    await system.takeBackEnding();
    request.mockResolvedValue({ cancelled: 2 });
    expect(await system.endNow()).toBe(2);
    expect(request.mock.calls.map((call) => call.slice(0, 2))).toEqual([
      ["GET", "/system/ending"],
      ["DELETE", "/system/ending"],
      ["POST", "/system/ending/now"],
    ]);
  });
});

describe("files", () => {
  it("count those matching a search, and delete by path", async () => {
    const { transport, request } = recording();
    request
      .mockResolvedValueOnce({ total: 3 })
      .mockResolvedValueOnce({ total: 1 })
      .mockResolvedValueOnce({ deleted: ["a/x.txt"] });
    const files = new FilesGroup(transport);
    expect(await files.count()).toBe(3);
    expect(await files.count("tax pdf")).toBe(1);
    expect(await files.delete(["a/x.txt", "b/y.txt"])).toEqual(["a/x.txt"]);
    expect(request.mock.calls.map((call) => call.slice(0, 3))).toEqual([
      ["GET", "/files/count"],
      ["GET", "/files/count?q=tax+pdf"],
      ["POST", "/files/delete", { paths: ["a/x.txt", "b/y.txt"] }],
    ]);
  });
});

describe("paged lists", () => {
  it("ask for the whole list without a page, as before", async () => {
    const { transport, request } = recording();
    await new FilesGroup(transport).list();
    await new NotificationsGroup(transport).list();
    expect(request.mock.calls.map((call) => call[1])).toEqual(["/files", "/notifications"]);
  });

  it("ask for a page, and files for those matching a search", async () => {
    const { transport, request } = recording();
    await new FilesGroup(transport).list("tax pdf", { offset: 50, limit: 50 });
    await new FilesGroup(transport).list("", { offset: 0, limit: 50 });
    await new NotificationsGroup(transport).list({ offset: 100, limit: 50 });
    expect(request.mock.calls.map((call) => call[1])).toEqual([
      "/files?q=tax+pdf&offset=50&limit=50",
      "/files?offset=0&limit=50",
      "/notifications?offset=100&limit=50",
    ]);
  });
});
