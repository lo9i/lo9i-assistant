// lo9i's Ask card for plugins' pages (docs/ask-card.md). The web app draws it, a tab at the right edge of the page that
// opens a panel over it, in the same place on every page. A page only includes this and says it can be asked about:
//
//   <script src="/_lo9i/ask-card.js"></script>
//   const ask = lo9i.offerAsk({ about: "HomeNet", getContext: () => "On HomeNet, 12 devices" });
//   ask.about("CafeNet"); // what the page shows changed
//
// The page's scripts can't read what the user types or send a question as the user, as they can't call the daemon
// (daemon/pages.py): they only say what the page shows, which goes to the assistant as data.
(() => {
  // The pages are served on the web app's port plus this (daemon/origins.py).
  const PAGES_PORT_OFFSET = 1;
  const OFFER = "lo9i:ask-card:offer";
  const GONE = "lo9i:ask-card:gone";
  const CONTEXT = "lo9i:ask-card:context";
  // What the page says it shows is cut to this (core/conversation/page_conversations.py cuts it again).
  const MAX_CONTEXT = 4000;

  function webAppOrigin() {
    const port = Number(location.port || (location.protocol === "https:" ? 443 : 80)) - PAGES_PORT_OFFSET;
    return `${location.protocol}//${location.host.replace(/:\d+$/, "")}:${port}`;
  }

  async function contextOf(getContext) {
    try {
      const context = getContext ? await getContext() : "";
      return String(context ?? "").slice(0, MAX_CONTEXT);
    } catch (error) {
      console.warn("lo9i Ask card: getContext failed", error);
      return "";
    }
  }

  /** Has the web app show the Ask card on this page. `about`: a few words naming what the page shows now (the trip or
   * host picked), for the panel's header; `getContext`: a function returning (or resolving to) a short text of what the
   * page shows, asked for before each question. Returns `{ about }`, to call when what's shown changes. */
  function offerAsk({ about = "", getContext } = {}) {
    const origin = webAppOrigin();
    let named = String(about ?? "");
    const tell = (message) => window.parent !== window && window.parent.postMessage(message, origin);
    const offer = () => tell({ type: OFFER, about: named });
    addEventListener("message", async (event) => {
      if (event.source !== window.parent || event.origin !== origin || event.data?.type !== CONTEXT) return;
      tell({ type: CONTEXT, id: event.data.id, context: await contextOf(getContext) });
    });
    // Another page may load in this frame, one without the card; going back to this one may bring it as it was.
    addEventListener("pagehide", () => tell({ type: GONE }));
    addEventListener("pageshow", (event) => event.persisted && offer());
    offer();
    return {
      about(text) {
        const next = String(text ?? "");
        if (next === named) return;
        named = next;
        offer();
      },
    };
  }

  window.lo9i = Object.assign(window.lo9i || {}, { offerAsk });
})();
