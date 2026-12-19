#!/usr/bin/env bash
# A copy of the database, kept 14 days. Run every night by mekuteriya-backup.timer
# as the postgres user. A backup is only real when it is ALSO kept on another
# machine: set BACKUP_COPY_TO (e.g. "user@backup-host:mekuteriya/", any rsync
# target) in /etc/default/mekuteriya-backup.
set -euo pipefail

DATABASE="${DATABASE:-mekuteriya}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/mekuteriya}"
KEEP_DAYS="${KEEP_DAYS:-14}"

mkdir -p "$BACKUP_DIR"
file="$BACKUP_DIR/$DATABASE-$(date +%Y-%m-%d).dump"
pg_dump --format=custom --file="$file.part" "$DATABASE"
mv "$file.part" "$file"  # only a finished dump gets the real name
find "$BACKUP_DIR" -name "$DATABASE-*.dump" -mtime +"$KEEP_DAYS" -delete

if [[ -n "${BACKUP_COPY_TO:-}" ]]; then
    rsync -a "$file" "$BACKUP_COPY_TO"
fi
echo "Backed up $DATABASE to $file"
