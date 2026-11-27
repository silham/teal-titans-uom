#!/usr/bin/env bash
# Back up the database (and the uploaded images) to ./backups, on this machine only.
#
#   scripts/backup.sh [directory]
#
# Nothing is sent anywhere: copying the files off the machine, encrypting them and keeping them for the
# right time is the operator's job (see docs/OPERATIONS.md). The dump does NOT contain the secret keys
# (NIC_HASH_KEY, DATA_ENCRYPTION_KEY, ERX_SIGNING_KEY, SESSION_SECRET): keep those backed up separately,
# or the restored data's NICs cannot be read or found and e-prescriptions fail their seal check.
set -euo pipefail
cd "$(dirname "$0")/.."
COMPOSE=${COMPOSE:-docker compose}
OUT=${1:-backups}
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
umask 077
mkdir -p "$OUT"

$COMPOSE exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$OUT/pharmalens-$STAMP.dump"
$COMPOSE exec -T api sh -c 'mkdir -p /app/uploads && tar -C /app -cz uploads' > "$OUT/uploads-$STAMP.tar.gz"
SUM=$(command -v sha256sum || echo "shasum -a 256")   # Linux, or macOS
(cd "$OUT" && $SUM "pharmalens-$STAMP.dump" "uploads-$STAMP.tar.gz" > "SHA256SUMS-$STAMP")
echo "Backed up to $OUT/pharmalens-$STAMP.dump and $OUT/uploads-$STAMP.tar.gz"
echo "Next: scripts/restore.sh $OUT/pharmalens-$STAMP.dump   (restores into a scratch database and verifies it)"
