import { describe, expect, it } from "vitest";
import { folderName, fullPath, homeShown, inHome, onPath, opening } from "./folderPick";

describe("folderPick", () => {
  const home = "/Users/me";

  it("takes the page's start folder as a path in the home folder's tree", () => {
    expect(inHome("~/projects", home)).toBe("projects");
    expect(inHome("/Users/me/projects/app/", home)).toBe("projects/app");
    expect(inHome("~", home)).toBe("");
    expect(inHome(home, home)).toBe("");
    expect(inHome(null, home)).toBe("");
  });

  it("starts at the home folder for one outside it", () => {
    expect(inHome("/etc", home)).toBe("");
    expect(inHome("/Users/meme", home)).toBe("");
    expect(inHome("~/../other", home)).toBe("");
  });

  it("opens each folder down to it and answers with full paths", () => {
    expect(opening("projects/app")).toEqual(["projects", "projects/app"]);
    expect(opening("")).toEqual([]);
    expect(fullPath(home, "projects/app")).toBe("/Users/me/projects/app");
    expect(fullPath(home, "")).toBe(home);
    expect(homeShown("projects")).toBe("~/projects");
    expect(homeShown("")).toBe("~");
  });

  it("shows a hidden folder only on the way to the start folder", () => {
    expect(onPath(".lo9i", ".lo9i/claude-workspace")).toBe(true);
    expect(onPath(".lo9i/claude-workspace", ".lo9i/claude-workspace")).toBe(true);
    expect(onPath(".lo9", ".lo9i/claude-workspace")).toBe(false);
    expect(onPath(".config", "projects")).toBe(false);
  });

  it("names a quick choice by its last folder", () => {
    expect(folderName("/Users/me/projects/app/")).toBe("app");
    expect(folderName("/")).toBe("/");
  });
});
