#!/usr/bin/env bash
set -euo pipefail
umask 077
compose=(docker compose --env-file .env -f compose.production.yaml)
backup_dir="${BACKUP_DIR:-./backups}"
mkdir -p "$backup_dir"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
archive="$backup_dir/lexguard-$timestamp.dump.enc"
read -r -s -p 'Offline backup encryption password: ' backup_pass
printf '\n'
export backup_pass
trap 'unset backup_pass' EXIT
docker volume inspect lexguard-production_pgdata >/dev/null
"${compose[@]}" exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' |
    openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:backup_pass -out "$archive"
echo "Encrypted database backup written to $archive"
echo 'Store a separate offline copy of LEXGUARD_KEY with the backup.'
