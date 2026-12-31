#!/usr/bin/env bash
# Proves the newest backup can be restored: downloads it, loads the database
# into a private, temporary Postgres, and checks that every photo is there.
# Never touches the live database or files.
set -euo pipefail

WORK=$(mktemp -d /tmp/verify.XXXXXX)
PG="$WORK/pg"
cleanup() {
    [ -f "$PG/postmaster.pid" ] && su postgres -c "pg_ctl -D $PG -m immediate stop" >/dev/null
    rm -rf "$WORK"
}
trap cleanup EXIT
fail() { echo "RESTORE TEST FAILED: $*" >&2; exit 1; }

restic check
restic restore latest --host binventory-hosted --target "$WORK/files"
DUMP="$WORK/files/staging/binventory.dump"
[ -s "$DUMP" ] || fail "the backup has no database"
[ -n "$(find "$DUMP" -mmin -2880)" ] || fail "the newest backup is over two days old"

# Reachable only through a socket in $WORK.
chmod 755 "$WORK"
install -d -o postgres "$PG"
su postgres -c "initdb -D $PG -A trust -E UTF8 --locale=C" >/dev/null
su postgres -c "pg_ctl -D $PG -w -l $PG/log -o \"-c listen_addresses='' -c unix_socket_directories=$PG -c shared_buffers=16MB\" start" >/dev/null
export PGHOST="$PG" PGUSER=postgres
createdb restored
pg_restore --exit-on-error --no-owner -d restored "$DUMP"
query() { psql -d restored -v ON_ERROR_STOP=1 -Atc "$1"; }

query "SELECT storage_key FROM attachments UNION ALL SELECT thumbnail_storage_key FROM attachments" > "$WORK/keys"
missing=0
while IFS= read -r key; do
    [ -e "$WORK/files/minio-data/binventory/$key/xl.meta" ] || missing=$((missing + 1))
done < "$WORK/keys"
[ "$missing" -eq 0 ] || fail "$missing photo files are missing"

for db in "$WORK"/files/staging/extra/*.db; do
    [ -e "$db" ] || continue
    [ "$(sqlite3 "$db" 'PRAGMA integrity_check')" = ok ] || fail "$(basename "$db") is damaged"
    echo "$(basename "$db"): ok"
done

counts=$(query "SELECT (SELECT count(*) FROM users) || ' accounts, ' || (SELECT count(*) FROM items) || ' items'")
echo "RESTORE TEST PASSED: $counts, $(wc -l < "$WORK/keys") photo files"
