// Dialogs drawn in place, in the flow of what holds them, instead of over the page: the Ask card (routes/ask-card), a
// small frame inside a plugin's page, has no page to cover. Modal reads it, so what a run asks (ApprovalModal and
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
