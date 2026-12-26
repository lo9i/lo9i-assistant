#!/usr/bin/env bash
# Runs a command once no other build of this checkout runs. Builds share .svelte-kit and src/lo9i/daemon/webui: two at
# once left the page of one with the scripts of the other, which shows blank. The system frees the lock when the
# command ends, however it ends.
#
# Usage: bash one-build.sh <command> [argument ...]
set -euo pipefail
cd "$(dirname "$0")"
LOCK=node_modules/.build.lock
if command -v flock >/dev/null; then
  exec flock "$LOCK" "$@"
fi
exec lockf -k "$LOCK" "$@"
