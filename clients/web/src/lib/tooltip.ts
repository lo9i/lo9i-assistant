// A button's tooltip, shown sooner than the browser's own `title` (about a second) and beside the button, where the
// window's edge doesn't cut it: {@attach tooltip(text, "left")}. It looks as the sidebar's (app.css, .tip). It goes in
// the page's body, since a panel with a blurred ground would hold and cut even a fixed element inside it.
import type { Attachment } from "svelte/attachments";

export type TipSide = "left" | "below";

export const TIP_DELAY_MS = 150;
const GAP = 8;
// How near the window's edges it may get.
const MARGIN = 4;

export function tooltip(text: string, side: TipSide): Attachment<HTMLElement> {
  return (target) => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let tip: HTMLElement | null = null;

    const hide = () => {
      clearTimeout(timer);
      tip?.remove();
      tip = null;
    };
    const show = () => {
      hide();
      tip = drawn(text);
      place(tip, target.getBoundingClientRect(), side);
    };
    const soon = () => {
      clearTimeout(timer);
      timer = setTimeout(show, TIP_DELAY_MS);
    };
    // A click focuses the button too: only the keyboard's focus shows it.
    const focused = () => {
      if (target.matches(":focus-visible")) soon();
    };

    const listeners = { mouseenter: soon, mouseleave: hide, focus: focused, blur: hide, click: hide };
    for (const [event, listener] of Object.entries(listeners)) target.addEventListener(event, listener);
    return () => {
      hide();
      for (const [event, listener] of Object.entries(listeners)) target.removeEventListener(event, listener);
    };
  };
}

function drawn(text: string): HTMLElement {
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.setAttribute("role", "tooltip");
  tip.textContent = text;
  document.body.append(tip);
  return tip;
}

function place(tip: HTMLElement, target: DOMRect, side: TipSide): void {
  const { width, height } = tip.getBoundingClientRect();
  const left = side === "left" ? target.left - GAP - width : target.left + (target.width - width) / 2;
  const top = side === "left" ? target.top + (target.height - height) / 2 : target.bottom + GAP;
  tip.style.left = `${within(left, window.innerWidth - width)}px`;
  tip.style.top = `${within(top, window.innerHeight - height)}px`;
}

function within(at: number, room: number): number {
  return Math.max(MARGIN, Math.min(at, room - MARGIN));
}
