import { describe, expect, it } from "vitest";
import { checkTime } from "./followUps";

describe("checkTime", () => {
  const now = new Date("2026-12-12T15:00:00Z");

  it("shows only the time for a check later today", () => {
    expect(checkTime("2026-12-12T17:35:00Z", now, "UTC")).toBe("17:35");
  });

  it("shows the day too for a check on another day", () => {
    expect(checkTime("2026-12-13T09:05:00Z", now, "UTC")).toContain("09:05");
    expect(checkTime("2026-12-13T09:05:00Z", now, "UTC")).not.toBe("09:05");
  });

  it("reads the day in the browser's time zone", () => {
    expect(checkTime("2026-12-13T01:30:00Z", now, "America/Argentina/Buenos_Aires")).toBe("22:30");
  });
});
