// The web app's theme for plugins' pages (docs/page-assets.md): data-theme="light" on <html> when the app is light, which
// page.css follows. A page can't read the app's theme (it's its own origin), so the app says it: in the page's first
// address (?theme=light) and, when it changes, in a message to its frame. Kept for the page's next pages, which come
// without it. Include it in <head> before the styles, not deferred, so the page is never drawn in the other theme.
(() => {
  const KEY = "lo9i.page-theme";
  const apply = (theme) => {
    if (theme === "light") document.documentElement.dataset.theme = "light";
    else delete document.documentElement.dataset.theme;
  };
  const keep = (theme) => {
    try {
      localStorage.setItem(KEY, theme);
    } catch {
      // This page only.
    }
  };
  let theme = new URLSearchParams(location.search).get("theme");
  if (theme) keep(theme);
  else {
    try {
      theme = localStorage.getItem(KEY);
    } catch {
      theme = null;
    }
  }
  apply(theme);
  addEventListener("message", (event) => {
    if (event.source !== parent || event.data?.type !== "lo9i:theme") return;
    apply(event.data.theme);
    keep(event.data.theme);
  });
})();
