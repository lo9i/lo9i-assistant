import { describe, expect, it } from "vitest";
import { fullPath, homeShown, inHome, opening } from "./folderPick";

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
});
