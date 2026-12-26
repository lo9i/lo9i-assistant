/** The address of a Settings tab under `settings` (the page's own), keeping what `query` picks in it (?d=<device id>). */
export function settingsTab(settings: string, tab: string, query?: URLSearchParams): string {
  const kept = [...(query ?? [])].filter(([name]) => name !== "tab");
  return `${settings}?${new URLSearchParams([["tab", tab], ...kept])}`;
}
