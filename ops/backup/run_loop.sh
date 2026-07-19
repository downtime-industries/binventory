#!/usr/bin/env bash
# Runs backup.sh once per day: immediately on container start, then every
# 24h after. Deliberately not cron - a plain sleep loop needs no scheduler
# daemon or extra syscalls (some container runtimes restrict the
# setpgid/setsid calls busybox crond depends on), which matters more for a
# single home-lab box than hitting an exact wall-clock time would.
set -euo pipefail

while true; do
    /usr/local/bin/backup.sh
    sleep 86400
done
