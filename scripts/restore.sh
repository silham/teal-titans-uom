#!/usr/bin/env bash
# Restore a backup into a FRESH, separate database and check it. The live database is never touched.
#
#   scripts/restore.sh backups/pharmalens-<stamp>.dump [new_database_name]
#
# The checks run with the keys in this environment (.env): they fail if NIC_HASH_KEY, DATA_ENCRYPTION_KEY
# or ERX_SIGNING_KEY differ from the ones the data was written with. To go live on the restored copy, point
# DATABASE_URL at it (or rename it) after you have looked at the result.
set -euo pipefail
cd "$(dirname "$0")/.."
COMPOSE=${COMPOSE:-docker compose}
DUMP=${1:?usage: scripts/restore.sh <dump file> [database name]}
NAME=${2:-pharmalens_restore}
[[ "$NAME" =~ ^[a-z_][a-z0-9_]*$ ]] || { echo "Database name must be lower-case letters, digits and underscores."; exit 2; }
[[ -f "$DUMP" ]] || { echo "No such file: $DUMP"; exit 2; }

exists=$($COMPOSE exec -T db sh -c "psql -U \"\$POSTGRES_USER\" -d postgres -tAc \"SELECT 1 FROM pg_database WHERE datname = '$NAME'\"")
if [[ -n "${exists//[[:space:]]/}" ]]; then
  echo "Database $NAME already exists. Restoring over a migrated database fails, so choose a new name (or drop it yourself)."
  exit 1
fi
$COMPOSE exec -T db sh -c "createdb -U \"\$POSTGRES_USER\" $NAME"
$COMPOSE exec -T db sh -c "pg_restore -U \"\$POSTGRES_USER\" -d $NAME --no-owner --exit-on-error" < "$DUMP"
echo "Restored into database $NAME. Checking it with this environment's keys..."
$COMPOSE run --rm --no-deps api sh -c "DATABASE_URL=\"\${DATABASE_URL%/*}/$NAME\" python -m pharmalens.ops verify-restore"
