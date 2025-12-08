#!/bin/bash
# Health Data Aggregator - Setup Script

set -e

echo "🏥 Health Data Aggregator - Setup"
echo "================================="

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check for required tools
check_requirements() {
    echo -e "\n${YELLOW}Checking requirements...${NC}"
    
    # Check Docker
    if ! command -v docker &> /dev/null; then
        echo -e "${RED}Docker is not installed. Please install Docker first.${NC}"
        exit 1
    fi
    echo -e "${GREEN}✓ Docker installed${NC}"
    
    # Check Docker Compose
    if ! command -v docker-compose &> /dev/null && ! docker compose version &> /dev/null; then
        echo -e "${RED}Docker Compose is not installed.${NC}"
        exit 1
    fi
    echo -e "${GREEN}✓ Docker Compose installed${NC}"
    
    # Check Python
    if command -v python3 &> /dev/null; then
        echo -e "${GREEN}✓ Python3 installed ($(python3 --version))${NC}"
    else
        echo -e "${YELLOW}⚠ Python3 not found (optional for local development)${NC}"
    fi
    
    # Check Node.js
    if command -v node &> /dev/null; then
        echo -e "${GREEN}✓ Node.js installed ($(node --version))${NC}"
    else
        echo -e "${YELLOW}⚠ Node.js not found (optional for local development)${NC}"
    fi
}

# Create environment file
setup_env() {
    echo -e "\n${YELLOW}Setting up environment...${NC}"
    
    if [ ! -f .env ]; then
        cp .env.example .env
        
        # Generate random secret key
        SECRET_KEY=$(openssl rand -hex 32)
        if [[ "$OSTYPE" == "darwin"* ]]; then
            sed -i '' "s/SECRET_KEY=.*/SECRET_KEY=$SECRET_KEY/" .env
        else
            sed -i "s/SECRET_KEY=.*/SECRET_KEY=$SECRET_KEY/" .env
        fi
        
        echo -e "${GREEN}✓ Created .env file with generated secret key${NC}"
    else
        echo -e "${GREEN}✓ .env file already exists${NC}"
    fi
}

# Start services
start_services() {
    echo -e "\n${YELLOW}Starting services...${NC}"
    
    docker compose up -d postgres
    
    echo -e "${GREEN}✓ Database started${NC}"
    
    # Wait for database to be ready
    echo "Waiting for database..."
    sleep 5
    
    # Run migrations
    if [ -d "backend" ]; then
        echo "Running database migrations..."
        docker compose run --rm backend alembic upgrade head || true
    fi
}

# Build and start all services
start_all() {
    echo -e "\n${YELLOW}Building and starting all services...${NC}"
    
    docker compose up -d --build
    
    echo -e "${GREEN}✓ All services started${NC}"
}

# Print status
print_status() {
    echo -e "\n${GREEN}=================================${NC}"
    echo -e "${GREEN}Setup Complete!${NC}"
    echo -e "${GREEN}=================================${NC}"
    echo ""
    echo "Services running:"
    echo "  - Backend API: http://localhost:8000"
    echo "  - API Docs:    http://localhost:8000/docs"
    echo "  - Frontend:    http://localhost:3000"
    echo "  - PostgreSQL:  localhost:5432"
    echo ""
    echo "Useful commands:"
    echo "  docker compose logs -f        # View logs"
    echo "  docker compose down            # Stop services"
    echo "  docker compose restart backend # Restart backend"
    echo ""
}

# Main
main() {
    check_requirements
    setup_env
    start_services
    start_all
    print_status
}

# Parse arguments
case "$1" in
    --check)
        check_requirements
        ;;
    --env)
        setup_env
        ;;
    --start)
        start_services
        ;;
    --all)
        start_all
        ;;
    *)
        main
        ;;
esac
