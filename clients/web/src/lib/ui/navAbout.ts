// What each app in the sidebar is for, in its tooltip: the extras' plugins with a page. A plugin's own description
// says all it does, too long for one line; one from elsewhere shows its name alone.
import type { Key } from "$lib/i18n.svelte";

const APPS = new Map<string, Key>([
  ["hosts", "nav.about.hosts"],
  ["projects", "nav.about.projects"],
  ["expenses", "nav.about.expenses"],
  ["billing", "nav.about.billing"],
  ["watchlist", "nav.about.watchlist"],
  ["trips", "nav.about.trips"],
  ["wifi-radar", "nav.about.wifiRadar"],
  ["browser", "nav.about.browser"],
  ["factory", "nav.about.factory"],
]);

export function appAbout(plugin: string): Key | undefined {
  return APPS.get(plugin);
}
