#!/bin/bash
# Backup script for Health Data Aggregator

set -e

BACKUP_DIR=${BACKUP_DIR:-./backups}
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_NAME="health_db_backup_$TIMESTAMP"

echo "📦 Starting database backup..."

# Create backup directory
mkdir -p $BACKUP_DIR

# Get database credentials from environment or docker
POSTGRES_USER=${POSTGRES_USER:-health_user}
POSTGRES_DB=${POSTGRES_DB:-health_db}

# Dump database
echo "Dumping database..."
docker compose exec -T postgres pg_dump \
    -U $POSTGRES_USER \
    -d $POSTGRES_DB \
    --format=custom \
    --compress=9 \
    > "$BACKUP_DIR/$BACKUP_NAME.dump"

# Create tarball with timestamp
echo "Compressing backup..."
tar -czf "$BACKUP_DIR/$BACKUP_NAME.tar.gz" -C "$BACKUP_DIR" "$BACKUP_NAME.dump"
rm "$BACKUP_DIR/$BACKUP_NAME.dump"

# Calculate size
BACKUP_SIZE=$(du -h "$BACKUP_DIR/$BACKUP_NAME.tar.gz" | cut -f1)

echo "✅ Backup complete: $BACKUP_DIR/$BACKUP_NAME.tar.gz ($BACKUP_SIZE)"

# Cleanup old backups (keep last 7 days)
echo "Cleaning up old backups..."
find $BACKUP_DIR -name "health_db_backup_*.tar.gz" -mtime +7 -delete

echo "📦 Backup process finished"
