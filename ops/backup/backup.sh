#!/usr/bin/env bash
# Backs up a hosted deployment into one encrypted restic repository: a dump of
# Postgres, MinIO's data directory (mounted read-only at /minio-data), and any
# SQLite databases in /extra. To restore, see "Backups (hosted)" in GENERATION.md.
set -euo pipefail

log() { echo "[$(date -Iseconds)] $*"; }

exec 9>/tmp/backup.lock
flock -n 9 || { log "A backup is already running."; exit 1; }

# The same paths every time, so that a snapshot can be compared with the last.
STAGING=/staging
rm -rf "$STAGING"
mkdir -p "$STAGING/extra"
trap 'rm -rf "$STAGING"' EXIT

log "Starting backup"
# The database first: photos added after this are extra files, not missing ones.
PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h postgres -U binventory -d binventory -F custom -f "$STAGING/binventory.dump"
if [ -d /extra ]; then
    for db in /extra/*.db; do
        [ -e "$db" ] || continue
        sqlite3 "file:$db?mode=ro" ".backup '$STAGING/extra/$(basename "$db")'"
    done
fi

# Exit code 10 means there's no repository yet. Anything else, such as a wrong
# password or no network, must not end in creating a new one.
code=0
restic cat config >/dev/null || code=$?
if [ "$code" -eq 10 ]; then
    log "Creating the repository"
    restic init
elif [ "$code" -ne 0 ]; then
    log "Can't open the repository"
    exit "$code"
fi

restic unlock   # Only clears locks left by a run that died.
restic backup "$STAGING" /minio-data --host binventory-hosted
restic forget --group-by host --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune
log "Backup complete"
