#!/usr/bin/env bash

# Health Data Aggregator - Local Development Startup Script

set -Eeuo pipefail
# Always run from the script's directory
env_dir="$(cd -- "$(dirname -- "$0")" && pwd -P)"
cd -- "$env_dir"

echo "🏥 Starting Health Data Aggregator Backend..."

# Check if .env exists
if [ ! -f .env ]; then
    echo "📋 Creating .env from .env.example..."
    cp .env.example .env
    echo "⚠️  Please update .env with your configuration!"
fi

# Create virtual environment if not exists
if [ ! -d "venv" ]; then
    echo "🐍 Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
source venv/bin/activate

# Add parent directory to PYTHONPATH for data_pipeline access
export PYTHONPATH="${PYTHONPATH:-}:$(dirname "$env_dir")"

# Install dependencies
echo "📦 Installing dependencies..."
pip install -r requirements.txt

# # Run migrations
# echo "🗄️ Running database migrations..."
# alembic upgrade head

# Start the server
echo "🚀 Starting FastAPI server..."
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
