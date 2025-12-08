#!/bin/bash
# Deploy script for Health Data Aggregator

set -e

echo "🚀 Deploying Health Data Aggregator..."

# Configuration
ENVIRONMENT=${1:-production}
TAG=${2:-latest}

echo "Environment: $ENVIRONMENT"
echo "Tag: $TAG"

# Pull latest images
echo "Pulling images..."
docker compose -f docker-compose.yml -f docker-compose.$ENVIRONMENT.yml pull

# Run database migrations
echo "Running migrations..."
docker compose run --rm backend alembic upgrade head

# Restart services with zero downtime
echo "Restarting services..."
docker compose -f docker-compose.yml -f docker-compose.$ENVIRONMENT.yml up -d --no-deps backend frontend

# Health check
echo "Running health checks..."
sleep 10

HEALTH_STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/api/v1/health)
if [ "$HEALTH_STATUS" = "200" ]; then
    echo "✅ Backend health check passed"
else
    echo "❌ Backend health check failed (status: $HEALTH_STATUS)"
    exit 1
fi

# Cleanup old images
echo "Cleaning up..."
docker image prune -f

echo "✅ Deployment complete!"
