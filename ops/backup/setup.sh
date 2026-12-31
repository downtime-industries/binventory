#!/usr/bin/env bash
# Asks for the off-site storage details, proves that a backup and a restore
# work, and only then turns nightly backups on. Run it on the server.
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
[ -f .env ] || { echo "There's no .env in $PWD." >&2; exit 1; }
compose() { docker compose -f docker-compose.yml -f docker-compose.hosted.yml "$@"; }
current() { sed -n "s/^$1=//p" .env | tail -n1; }

read -rp "Endpoint (like s3.us-west-002.backblazeb2.com): " endpoint
read -rp "Bucket name: " bucket
read -rp "Key ID: " key_id
read -rsp "Application key (hidden as you paste it): " key; echo
endpoint=${endpoint#https://}; endpoint=${endpoint%/}
for value in "$endpoint" "$bucket" "$key_id" "$key"; do
    [[ "$value" =~ ^[A-Za-z0-9./+_=:-]+$ ]] || { echo "One of those is empty or has a space in it. Nothing was changed." >&2; exit 1; }
done

repository="s3:https://$endpoint/$bucket"
password=$(current RESTIC_PASSWORD)
# A repository keeps its password for life, so only a new one gets a new one.
if [ "$(current RESTIC_REPOSITORY)" != "$repository" ] || [ ${#password} -lt 20 ]; then
    password=$(head -c 32 /dev/urandom | base64 | tr -d '/+=\n')
fi

echo
echo "Backup password: $password"
echo "Save it in your password manager now. Without it, nobody can open the backups, and"
echo "if this machine is lost, that copy is the only one."
read -rp "Type 'saved' once you have: " answer
[ "$answer" = saved ] || { echo "Stopped. Nothing was changed."; exit 1; }

cp -p .env .env.before-backups
undo() { mv .env.before-backups .env; echo "That didn't work, so .env is back as it was. See the error above." >&2; }
trap undo EXIT
grep -vE '^(RESTIC_REPOSITORY|RESTIC_PASSWORD|BACKUP_S3_ACCESS_KEY_ID|BACKUP_S3_SECRET_ACCESS_KEY)=' .env.before-backups > .env.new || true
cat >> .env.new <<EOF
RESTIC_REPOSITORY=$repository
RESTIC_PASSWORD=$password
BACKUP_S3_ACCESS_KEY_ID=$key_id
BACKUP_S3_SECRET_ACCESS_KEY=$key
EOF
mv .env.new .env

compose build backup
# restic retries a wrong key for 15 minutes, so check it with a limit first.
# Exit code 10 is fine: it got in, and there's no repository yet.
echo "Checking the storage details..."
code=0
result=$(compose run --rm --no-deps -T backup timeout 45 restic cat config 2>&1) || code=$?
[ "$code" -eq 0 ] || [ "$code" -eq 10 ] || { echo "$result" >&2; exit 1; }
compose run --rm --no-deps backup backup.sh
compose run --rm --no-deps backup verify.sh
compose up -d --no-deps backup
trap - EXIT
rm .env.before-backups
echo
echo "Done. Backups run every night at 3:00, and a restore test every Sunday."
