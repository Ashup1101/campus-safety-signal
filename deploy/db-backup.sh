#!/usr/bin/env bash
# Nightly backup of the family data (v23): a pg_dump of the app's tables to the VM's own disk,
# 14 kept, readable by root only. Run by campus-safety-backup.timer. A copy off the VM (S3) needs
# the owner's decision on a storage key first (DECISIONS 2026-12-01).
# Overridable for tests: ENV_FILE, BACKUP_DIR, PG_DUMP.
set -euo pipefail

env_file=${ENV_FILE:-/etc/campus-safety/env}
dir=${BACKUP_DIR:-/opt/campus-safety/state/backups}
pg_dump=${PG_DUMP:-pg_dump}
keep=14

set -a
# shellcheck source=/dev/null
. "$env_file"
set +a
if [ -z "${DEMO_DATABASE_URL:-}" ]; then
  echo "no DEMO_DATABASE_URL in $env_file" >&2
  exit 1
fi

umask 077
mkdir -p "$dir"
stamp=$(date -u +%Y-%m-%dT%H%M%SZ)
"$pg_dump" --format=custom --no-owner --no-privileges --schema=public \
  --file="$dir/db-$stamp.dump" "$DEMO_DATABASE_URL"
ls -1 "$dir"/db-*.dump | sort -r | tail -n +$((keep + 1)) | xargs -r rm -f --
echo "backup ok: $(ls -1 "$dir"/db-*.dump | wc -l | tr -d ' ') kept"
