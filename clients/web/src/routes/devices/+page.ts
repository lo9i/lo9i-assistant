import { redirect } from "@sveltejs/kit";
import { resolve } from "$app/paths";
import { settingsTab } from "$lib/settingsTab";
import type { PageLoad } from "./$types";

// A page of its own before it was a Settings tab: its address goes there.
export const load: PageLoad = ({ url }) => {
  redirect(307, settingsTab(resolve("/settings"), "devices", url.searchParams));
};
