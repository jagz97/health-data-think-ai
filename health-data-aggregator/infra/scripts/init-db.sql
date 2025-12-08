-- Initialize Health Data Aggregator Database

-- Create extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";
CREATE EXTENSION IF NOT EXISTS "vector";  -- pgvector for RAG embeddings

-- Create custom types
DO $$ BEGIN
    CREATE TYPE metric_type AS ENUM (
        'steps', 'heart_rate', 'calories', 'sleep', 'weight',
        'distance', 'active_minutes', 'water', 'blood_pressure_systolic',
        'blood_pressure_diastolic', 'blood_oxygen', 'body_temperature'
    );
EXCEPTION
    WHEN duplicate_object THEN null;
END $$;

DO $$ BEGIN
    CREATE TYPE insight_type AS ENUM (
        'trend', 'correlation', 'anomaly', 'recommendation', 'pattern'
    );
EXCEPTION
    WHEN duplicate_object THEN null;
END $$;

DO $$ BEGIN
    CREATE TYPE severity_level AS ENUM ('info', 'warning', 'critical');
EXCEPTION
    WHEN duplicate_object THEN null;
END $$;

-- Create indexes for better query performance
-- These will be created on the tables once they exist via migrations

-- Grant permissions
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO health_user;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO health_user;

-- Log initialization
DO $$
BEGIN
    RAISE NOTICE 'Database initialized successfully';
END $$;
