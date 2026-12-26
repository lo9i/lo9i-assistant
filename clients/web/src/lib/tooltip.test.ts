// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TIP_DELAY_MS, tooltip } from "./tooltip";

const shown = () => document.querySelector("[role=tooltip]")?.textContent;

describe("tooltip", () => {
  let button: HTMLButtonElement;
  let detach: void | (() => void);

  beforeEach(() => {
    vi.useFakeTimers();
    button = document.createElement("button");
    document.body.append(button);
    detach = tooltip("Files", "left")(button);
  });
  afterEach(() => {
    detach?.();
    document.body.innerHTML = "";
    vi.useRealTimers();
  });

  const hover = () => {
    button.dispatchEvent(new MouseEvent("mouseenter"));
    vi.advanceTimersByTime(TIP_DELAY_MS);
  };

  it("shows shortly after the pointer comes, and goes when it leaves", () => {
    button.dispatchEvent(new MouseEvent("mouseenter"));
    expect(shown()).toBeUndefined();
    vi.advanceTimersByTime(TIP_DELAY_MS);
    expect(shown()).toBe("Files");
    button.dispatchEvent(new MouseEvent("mouseleave"));
    expect(shown()).toBeUndefined();
  });

  it("never shows for a pointer only passing by", () => {
    button.dispatchEvent(new MouseEvent("mouseenter"));
    button.dispatchEvent(new MouseEvent("mouseleave"));
    vi.advanceTimersByTime(TIP_DELAY_MS);
    expect(shown()).toBeUndefined();
  });

  it("goes with a click, and with its button", () => {
    hover();
    button.click();
    expect(shown()).toBeUndefined();
    hover();
    detach?.();
    expect(shown()).toBeUndefined();
  });
});
