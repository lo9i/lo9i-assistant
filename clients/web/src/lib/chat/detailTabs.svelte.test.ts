import { describe, expect, it } from "vitest";
import type { UploadedFile } from "$lib/api/types";
import type { Card } from "./backgroundWork";
import { attachmentTab, detailTabs, fileTab, pathIn } from "./detailTabs.svelte";

const card = (key: string) => ({ key, title: key }) as Card;

describe("detail tabs", () => {
  it("open each item once, in its conversation, and closing the one shown goes back to the chat", () => {
    detailTabs.open("a", card("x"));
    detailTabs.open("a", card("y"));
    detailTabs.open("a", card("x"));
    expect([detailTabs.of("a").open.map((c) => c.key), detailTabs.of("a").shown]).toEqual([["x", "y"], "x"]);
    expect(detailTabs.of("b").shown).toBeNull();
    detailTabs.close("a", "y");
    expect(detailTabs.of("a").shown).toBe("x");
    detailTabs.close("a", "x");
    expect(detailTabs.of("a")).toEqual({ open: [], shown: null });
  });

  it("open a file once, whichever folder it's reached from", () => {
    const file = fileTab("~", "/me", "app/src/x.py");
    expect([file.title, file.whole]).toEqual(["x.py", "/me/app/src/x.py"]);
    detailTabs.open("f", file);
    detailTabs.open("f", card("y"));
    detailTabs.open("f", fileTab("/me/app", "/me/app", "src/x.py"));
    expect(detailTabs.of("f")).toEqual({ open: [file, card("y")], shown: file.key });
  });

  it("open an attachment once, apart from another of the same name", () => {
    const [a, b] = ["1/shot.png", "2/shot.png"].map((path) => attachmentTab({ path, name: "shot.png" } as UploadedFile));
    detailTabs.open("g", a);
    detailTabs.open("g", b);
    detailTabs.open("g", { ...a });
    expect(detailTabs.of("g")).toEqual({ open: [a, b], shown: a.key });
  });

  it("say which file of a folder shows", () => {
    const { key } = fileTab("~", "/me", "app/x.py");
    expect([pathIn("/me/app", key), pathIn("/", key), pathIn("/me/ap", key)]).toEqual(["x.py", "me/app/x.py", null]);
    expect([pathIn("/me", "plugin:v"), pathIn("/me", null), pathIn("", key)]).toEqual([null, null, null]);
  });
});
