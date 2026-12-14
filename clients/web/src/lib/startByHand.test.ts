import { describe, expect, it } from "vitest";
import type { LogOptions, StartupStatus } from "./api/types";
import { startHelp } from "./startByHand";

const startup = (managed: boolean, platform: string): StartupStatus =>
  ({ enabled: managed, managed, includes_ollama: false, platform, starts_without_login: true, outdated: [] }) as StartupStatus;

const logs = {
  files: [
    { name: "errors", file_name: "errors.log", description: "", path: "/home/me/.lo9i/logs/errors.log", size: 1 },
    { name: "daemon", file_name: "daemon.log", description: "", path: "/home/me/.lo9i/logs/daemon.log", size: 1 },
  ],
  levels: [],
  components: [],
} as unknown as LogOptions;

describe("startHelp", () => {
  it("says lo9i daemon for a daemon started by hand", () => {
    expect(startHelp(startup(false, "macos"), logs).command).toBe("lo9i daemon");
  });

  it("says lo9i daemon before anything was read", () => {
    expect(startHelp(null, null)).toEqual({ command: "lo9i daemon", logs: "" });
  });

  it("kicks the LaunchDaemon when launchd started it", () => {
    expect(startHelp(startup(true, "macos"), logs).command).toBe("sudo launchctl kickstart -k system/com.lo9i.assistant");
  });

  it("restarts the systemd user service when systemd started it", () => {
    expect(startHelp(startup(true, "linux"), logs).command).toBe("systemctl --user restart lo9i-assistant");
  });

  it("gives the folder of the daemon's log", () => {
    expect(startHelp(null, logs).logs).toBe("/home/me/.lo9i/logs/");
  });
});
