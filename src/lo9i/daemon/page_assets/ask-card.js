// lo9i's Ask card for plugins' pages (docs/ask-card.md). A page includes it and mounts the card where it wants it:
//
//   <script src="/_lo9i/ask-card.js"></script>
//   lo9i.mountAskCard(document.getElementById("ask"), { getContext: () => "On HomeNet, 12 devices" });
//
// The card is the web app's own page (/app/ask-card), framed here: the page's scripts can't read what the user types
// or send a question as the user, as they can't call the daemon (daemon/pages.py). The page only says what it shows,
// when the card asks before each question (`getContext`), which goes to the assistant as data.
(() => {
  // The pages are served on the web app's port plus this (daemon/origins.py).
  const PAGES_PORT_OFFSET = 1;
  const SIZE = "lo9i:ask-card:size";
  const CONTEXT = "lo9i:ask-card:context";
  // What the page says it shows is cut to this (core/conversation/page_conversations.py cuts it again).
  const MAX_CONTEXT = 4000;

  function webAppOrigin() {
    const port = Number(location.port || (location.protocol === "https:" ? 443 : 80)) - PAGES_PORT_OFFSET;
    return `${location.protocol}//${location.host.replace(/:\d+$/, "")}:${port}`;
  }

  // lo9i serves a plugin's page under /<plugin>/.
  const pluginOfPage = () => decodeURIComponent(location.pathname.split("/")[1] || "");

  async function contextOf(getContext) {
    try {
      const context = getContext ? await getContext() : "";
      return String(context ?? "").slice(0, MAX_CONTEXT);
    } catch (error) {
      console.warn("lo9i Ask card: getContext failed", error);
      return "";
    }
  }

  /** Puts the card in `element`. `plugin`: the page's plugin, its own by default; `getContext`: a function returning
   * (or resolving to) a short text of what the page shows now. Returns `{ frame, destroy }`. */
  function mountAskCard(element, { plugin = pluginOfPage(), getContext } = {}) {
    const origin = webAppOrigin();
    const frame = document.createElement("iframe");
    frame.src = `${origin}/app/ask-card?plugin=${encodeURIComponent(plugin)}`;
    frame.title = "Ask the assistant";
    frame.setAttribute("allowtransparency", "true");
    // Hidden until the card says its height, which it does once drawn: while it loads, or when it can't (the daemon
    // away), the page shows nothing there rather than the browser's own grey page for a frame that failed.
    Object.assign(frame.style, { display: "block", width: "100%", height: "0", border: "0", background: "transparent", visibility: "hidden" });
    const heard = async (event) => {
      if (event.source !== frame.contentWindow || event.origin !== origin) return;
      const data = event.data || {};
      if (data.type === SIZE && Number.isFinite(data.height)) {
        frame.style.height = `${Math.ceil(data.height)}px`;
        frame.style.visibility = "visible";
      }
      if (data.type === CONTEXT) {
        frame.contentWindow.postMessage({ type: CONTEXT, id: data.id, context: await contextOf(getContext) }, origin);
      }
    };
    addEventListener("message", heard);
    element.replaceChildren(frame);
    return {
      frame,
      destroy() {
        removeEventListener("message", heard);
        frame.remove();
      },
    };
  }

  window.lo9i = Object.assign(window.lo9i || {}, { mountAskCard });
})();
