#!/usr/bin/env bash
# Daily backup script for PaperLens Docker deployment (PostgreSQL + Qdrant + app_data)
set -euo pipefail

BACKUP_ROOT="${BACKUP_DIR:-./backups}/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP_ROOT"

echo ">>> 1. Backing up PostgreSQL..."
docker compose -f deploy/docker-compose.yml exec -T postgres \
  pg_dump -U "${POSTGRES_USER:-paperlens}" "${POSTGRES_DB:-paperlens}" > "$BACKUP_ROOT/postgres.sql"

echo ">>> 2. Triggering Qdrant snapshot..."
curl -sf -X POST "http://127.0.0.1:6333/collections/chunks/snapshots" > "$BACKUP_ROOT/qdrant_snapshot.json" || true

echo ">>> 3. Archiving app_data..."
tar -czf "$BACKUP_ROOT/app_data.tar.gz" -C "${DATA_DIR:-./data}" . || true

echo "Backup completed at: $BACKUP_ROOT"
