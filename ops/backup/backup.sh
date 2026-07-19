#!/usr/bin/env bash
# Backs up both halves of a hosted deployment's state into one restic
# repository: a pg_dump of Postgres, and MinIO's on-disk data directory
# (mounted read-only into this container at /minio-data). One tool, one
# destination, one retention policy, one restore procedure - see
# GENERATION.md's "Backups (hosted)" section for the tested restore runbook.
set -euo pipefail

TIMESTAMP=$(date +%Y%m%d-%H%M%S)
DUMP_PATH="/tmp/binventory-${TIMESTAMP}.dump"

echo "[$(date -Iseconds)] Starting backup..."

PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h postgres -U binventory -d binventory -F custom -f "$DUMP_PATH"

if ! restic snapshots >/dev/null 2>&1; then
    echo "[$(date -Iseconds)] No existing repository found - initializing one."
    restic init
fi

restic backup "$DUMP_PATH" /minio-data --tag postgres --tag minio --host binventory-hosted

rm -f "$DUMP_PATH"

restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune

echo "[$(date -Iseconds)] Backup complete."
