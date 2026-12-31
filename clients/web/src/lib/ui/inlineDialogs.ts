// Dialogs drawn in place, in the flow of what holds them, instead of over the page: the Ask card of a
// plugin's page or a Settings one (pages/AskPanel.svelte) asks in its own narrow panel. Modal reads it, so what a run asks (ApprovalModal and
// what it shows) is the same there as in Chat.
import { getContext, setContext } from "svelte";

const KEY = Symbol("inlineDialogs");

/** Every dialog under this component is drawn in place. Call during component setup. */
export function provideInlineDialogs(): void {
  setContext(KEY, true);
}

export function inlineDialogs(): boolean {
  return getContext<boolean | undefined>(KEY) ?? false;
}
