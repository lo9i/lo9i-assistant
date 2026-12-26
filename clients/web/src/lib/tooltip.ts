// A button's tooltip, shown sooner than the browser's own `title` (about a second) and beside the button, where the
// window's edge doesn't cut it: {@attach tooltip("Files", "left")}, or its name, what it's for and a quieter note, each
// left out when not given: {@attach tooltip({ name, about, note }, "right")}. It looks as the sidebar's (app.css, .tip). It goes in
// the page's body, since a panel with a blurred ground would hold and cut even a fixed element inside it.
import type { Attachment } from "svelte/attachments";

/** "right" is past the sidebar holding the button, not over the rest of it. */
export type TipSide = "left" | "right" | "below" | "above";
export type Tip = { name?: string; about?: string; note?: string };

export const TIP_DELAY_MS = 150;
const GAP = 8;
// How near the window's edges it may get.
const MARGIN = 4;
const ID = "lo9i-tip";

export function tooltip(content: string | Tip, side: TipSide): Attachment<HTMLElement> {
  const said = typeof content === "string" ? { about: content } : content;
  return (target) => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let tip: HTMLElement | null = null;

    const hide = () => {
      clearTimeout(timer);
      if (tip) target.removeAttribute("aria-describedby");
      tip?.remove();
      tip = null;
    };
    const show = () => {
      hide();
      if (!said.name && !said.about && !said.note) return;
      tip = drawn(said);
      target.setAttribute("aria-describedby", ID);
      place(tip, target, side);
    };
    const soon = () => {
      clearTimeout(timer);
      timer = setTimeout(show, TIP_DELAY_MS);
    };
    // A click focuses the button too: only the keyboard's focus shows it.
    const focused = () => {
      if (target.matches(":focus-visible")) soon();
    };

    // Gone as soon as it's pressed: a press may start dragging the button's row.
    const listeners = { mouseenter: soon, mouseleave: hide, focus: focused, blur: hide, mousedown: hide, click: hide };
    for (const [event, listener] of Object.entries(listeners)) target.addEventListener(event, listener);
    return () => {
      hide();
      for (const [event, listener] of Object.entries(listeners)) target.removeEventListener(event, listener);
    };
  };
}

function drawn(said: Tip): HTMLElement {
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.setAttribute("role", "tooltip");
  tip.id = ID;
  if (said.name) tip.append(line("strong", said.name));
  if (said.about) tip.append(line("span", said.about));
  if (said.note) tip.append(line("small", said.note));
  document.body.append(tip);
  return tip;
}

function line(tag: string, text: string): HTMLElement {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

function place(tip: HTMLElement, button: HTMLElement, side: TipSide): void {
  const target = button.getBoundingClientRect();
  const { width, height } = tip.getBoundingClientRect();
  const lefts: Record<TipSide, () => number> = {
    left: () => target.left - GAP - width,
    right: () => (button.closest("aside") ?? button).getBoundingClientRect().right + GAP,
    below: () => target.left + (target.width - width) / 2,
    above: () => target.left + (target.width - width) / 2,
  };
  const left = lefts[side]();
  const top =
    side === "below" ? target.bottom + GAP : side === "above" ? target.top - GAP - height : target.top + (target.height - height) / 2;
  tip.style.left = `${within(left, window.innerWidth - width)}px`;
  tip.style.top = `${within(top, window.innerHeight - height)}px`;
}

function within(at: number, room: number): number {
  return Math.max(MARGIN, Math.min(at, room - MARGIN));
}
