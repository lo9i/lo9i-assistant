// The conversation the Ask card of the page on screen (a plugin's or one of Settings') shows while its panel is open (ui/pages/AskPanel.svelte): what
// it asks shows there, so the app doesn't announce it too (AppShell). Null with the panel closed or no card.
class AskCardShown {
  threadId = $state<string | null>(null);
}

export const askCardShown = new AskCardShown();
