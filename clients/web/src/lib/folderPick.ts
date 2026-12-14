// A folder a plugin's page asks for (lib/pages.ts, PICK_FOLDER), picked in the home folder's tree
// (ui/chat/folder/FolderPicker.svelte). The tree's paths are relative to the home folder (GET /folders/home), the
// page's are full: `start` comes as ~/projects or /Users/me/projects, and the answer goes back as a full path.

/** `start` as a path in the home folder's tree: "" for the home folder itself, and for one outside it. */
export function inHome(start: string | null, home: string): string {
  if (!start || start === "~") return "";
  const relative = start.startsWith("~/")
    ? start.slice(2)
    : start === home
      ? ""
      : start.startsWith(`${home}/`)
        ? start.slice(home.length + 1)
        : "";
  const parts = relative.split("/").filter((part) => part && part !== ".");
  return parts.includes("..") ? "" : parts.join("/");
}

/** The folders to open, outermost first, to show `path`: projects, projects/app for projects/app. */
export function opening(path: string): string[] {
  const parts = path.split("/").filter(Boolean);
  return parts.map((_, i) => parts.slice(0, i + 1).join("/"));
}

/** A path in the tree as the full path the page is answered with. */
export function fullPath(home: string, path: string): string {
  return path ? `${home.replace(/\/$/, "")}/${path}` : home;
}

/** A path in the tree as the user would write it: ~/projects, ~ for the home folder. */
export function homeShown(path: string): string {
  return path ? `~/${path}` : "~";
}
