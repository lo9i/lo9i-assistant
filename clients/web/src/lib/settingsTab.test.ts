import { describe, expect, it, vi } from "vitest";

vi.mock("$app/paths", () => ({ resolve: (path: string) => `/app${path}` }));

const { settingsTab } = await import("./settingsTab");
const devices = await import("../routes/devices/+page");
const usage = await import("../routes/usage/+page");

/** Where a route that only redirects sends `address`. */
function redirected(load: (event: never) => void, address: string): string {
  try {
    load({ url: new URL(address, "http://localhost") } as never);
  } catch (e) {
    return (e as { location: string }).location;
  }
  throw new Error("It didn't redirect");
}

describe("settingsTab", () => {
  it("keeps what the query picks, never another tab", () => {
    expect(settingsTab("/app/settings", "devices")).toBe("/app/settings?tab=devices");
    expect(settingsTab("/app/settings", "devices", new URLSearchParams("tab=model&d=d1"))).toBe("/app/settings?tab=devices&d=d1");
  });
});

describe("the addresses Devices and Usage had", () => {
  it("go to their Settings tabs", () => {
    expect(redirected(devices.load, "/app/devices")).toBe("/app/settings?tab=devices");
    expect(redirected(devices.load, "/app/devices?d=d1")).toBe("/app/settings?tab=devices&d=d1");
    expect(redirected(usage.load, "/app/usage")).toBe("/app/settings?tab=usage");
  });
});
