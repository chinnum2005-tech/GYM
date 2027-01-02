#!/usr/bin/env bash
set -euo pipefail
# Dumps hold member data: keep them readable by this user only.
umask 077

# Automated PostgreSQL backup script for Apex Iron Gym
# Usage: DATABASE_URL="postgresql://..." ./scripts/backup_postgres.sh

BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/apex_iron_${TIMESTAMP}.sql.gz"

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "ERROR: DATABASE_URL environment variable is required." >&2
  exit 1
fi

# Strip SQLAlchemy driver prefix (+psycopg2) for pg_dump compatibility
PG_URL="${DATABASE_URL/+psycopg2/}"

mkdir -p "$BACKUP_DIR"
echo "[backup] Dumping database to ${OUT_FILE}..."
# Write to a temporary name so a failed dump is never mistaken for a backup.
trap 'rm -f "${OUT_FILE}.part"' EXIT
# Options go before the connection string: not every pg_dump build accepts them after it.
pg_dump --no-owner --no-acl "$PG_URL" | gzip > "${OUT_FILE}.part"
gzip -t "${OUT_FILE}.part"
mv "${OUT_FILE}.part" "$OUT_FILE"

echo "[backup] Pruning backups older than ${RETENTION_DAYS} days..."
find "$BACKUP_DIR" -name "apex_iron_*.sql.gz" -type f -mtime +"$RETENTION_DAYS" -delete
echo "[backup] Completed successfully: ${OUT_FILE}"
