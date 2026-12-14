// What the reconnecting notice says once the daemon has been away too long to be a restart: how to start it by hand
// on its computer, and where its log is. Read while the daemon is reachable, since it can't be asked once it's away.
import type { LogOptions, StartupStatus } from "./api/types";

/** How long the daemon may be away before the notice stops reading as a restart: a restart takes a few seconds, a
 * slow one (plugins starting, an update's install) well under this. */
export const GIVE_UP_MS = 45_000;

// The daemon's start at boot (src/lo9i/daemon/launchd.py's DAEMON_LABEL, systemd.py's SERVICE).
const LAUNCHD_LABEL = "com.lo9i.assistant";
const SYSTEMD_SERVICE = "lo9i-assistant";

export type StartHelp = { command: string; logs: string };

/** The command that starts it again the way it was started, and the folder its log files are in ("" when unknown). */
export function startHelp(startup: StartupStatus | null, logs: LogOptions | null): StartHelp {
  return { command: startCommand(startup), logs: logsFolder(logs) };
}

function startCommand(startup: StartupStatus | null): string {
  if (startup?.managed && startup.platform === "macos") return `sudo launchctl kickstart -k system/${LAUNCHD_LABEL}`;
  if (startup?.managed && startup.platform === "linux") return `systemctl --user restart ${SYSTEMD_SERVICE}`;
  return "lo9i daemon";
}

function logsFolder(logs: LogOptions | null): string {
  const path = logs?.files.find((f) => f.name === "daemon")?.path ?? "";
  const slash = path.lastIndexOf("/");
  return slash > 0 ? path.slice(0, slash + 1) : "";
}
