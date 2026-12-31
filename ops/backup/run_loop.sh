#!/usr/bin/env bash
# Backs up on start and then every night at 3:00 in $TZ, and runs the restore
# test on Sundays. A failure is tried again after an hour. Deliberately not
# cron: some container runtimes restrict the calls busybox crond depends on.
set -uo pipefail

# Set BACKUP_PING_URL to a healthchecks.io-style address to be told when
# backups fail, or stop.
ping() { [ -z "${BACKUP_PING_URL:-}" ] || wget -q -T 20 -O /dev/null "$BACKUP_PING_URL$1" || echo "Couldn't reach BACKUP_PING_URL"; }

while true; do
    if backup.sh && { [ "$(date +%u)" != 7 ] || verify.sh; }; then
        ping ""
        now=$(date +%s)
        next=$(date -d "03:00" +%s)
        [ "$next" -gt "$now" ] || next=$((next + 86400))
        sleep $((next - now))
    else
        echo "[$(date -Iseconds)] BACKUP FAILED. Trying again in an hour."
        ping "/fail"
        sleep 3600
    fi
done
