// The conversation the Ask card of the plugin page on screen is on (routes/ask-card says it, routes/pages/[name] keeps
// it): what it asks shows in the card, so the app doesn't announce it too (AppShell). Null with no card on screen.
class AskCardShown {
  threadId = $state<string | null>(null);
}

export const askCardShown = new AskCardShown();
