#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# -ne 1 || ! -f "$1" ]]; then
  echo 'Usage: ./restore.sh <encrypted-database-dump>' >&2
  exit 2
fi
compose=(docker compose --env-file .env -f compose.production.yaml)
read -r -s -p 'Backup encryption password: ' backup_pass
printf '\n'
export backup_pass
trap 'unset backup_pass' EXIT
openssl enc -d -aes-256-cbc -pbkdf2 -pass env:backup_pass -in "$1" |
    "${compose[@]}" exec -T db sh -c 'pg_restore --single-transaction --exit-on-error --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
echo 'Database restored. Verify the installation with the deployment health check.'
echo 'Encrypted document data additionally requires the original LEXGUARD_KEY.'
