"""
Application Configuration Module.

This module provides centralized configuration management using Pydantic settings.
All environment variables are loaded and validated here, providing type-safe access
to configuration values throughout the application.

Environment variables can be set in:
    - .env file (automatically loaded)
    - System environment variables
    - Docker environment configuration

Example:
    >>> from app.config import settings
    >>> print(settings.APP_NAME)
    'Health Data Aggregator'
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.

    This class uses Pydantic's BaseSettings to automatically load and validate
    environment variables. Values can be overridden via .env file or environment.

    Attributes:
        APP_NAME: Display name for the application.
        DEBUG: Enable debug mode with verbose logging.
        ENVIRONMENT: Current environment (development, staging, production).
        DATABASE_URL: PostgreSQL async connection string.
        SECRET_KEY: JWT signing key - MUST be changed in production.
        ALGORITHM: JWT algorithm (default: HS256).
        ACCESS_TOKEN_EXPIRE_MINUTES: JWT token lifetime in minutes.
        AWS_REGION: AWS region for Bedrock and other AWS services.
        AWS_ACCESS_KEY_ID: AWS credentials for Bedrock access.
        AWS_SECRET_ACCESS_KEY: AWS credentials for Bedrock access.
        BEDROCK_MODEL_ID: Claude model ID for Bedrock (currently unused).
        OPENAI_API_KEY: API key for OpenAI embeddings and chat.
        OPENAI_EMBEDDING_MODEL: Model for generating embeddings.
        CORS_ORIGINS: Allowed origins for CORS (restrict in production).
        AUTO_SEED_DATA: Auto-seed demo data on startup.
        AUTO_INDEX_EMBEDDINGS: Auto-index embeddings on startup.
        DEFAULT_USER_EMAIL: Demo user email for development.
        DEFAULT_USER_PASSWORD: Demo user password for development.
    """

    # =========================================================================
    # Application Settings
    # =========================================================================
    APP_NAME: str = "Health Data Aggregator"
    DEBUG: bool = False
    ENVIRONMENT: str = "development"

    # =========================================================================
    # Database Configuration
    # =========================================================================
    DATABASE_URL: str = ""

    # =========================================================================
    # Security Configuration
    # =========================================================================
    SECRET_KEY: str = "your-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # =========================================================================
    # AWS Configuration (for Bedrock integration)
    # =========================================================================
    AWS_REGION: str = "us-east-1"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""

    # Bedrock model (currently unused - using OpenAI instead)
    BEDROCK_MODEL_ID: str = "anthropic.claude-3-sonnet-20240229-v1:0"

    # =========================================================================
    # OpenAI Configuration (active LLM provider)
    # =========================================================================
    OPENAI_API_KEY: str = ""
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"

    # =========================================================================
    # CORS Configuration
    # =========================================================================
    # Use ["*"] for development, restrict to specific origins in production
    CORS_ORIGINS: list[str] = ["*"]

    # =========================================================================
    # Data Seeding Configuration
    # =========================================================================
    AUTO_SEED_DATA: bool = True
    AUTO_INDEX_EMBEDDINGS: bool = True
    DEFAULT_USER_EMAIL: str = "demo@healthdata.dev"
    DEFAULT_USER_PASSWORD: str = "demo123456"

    @property
    def APPLE_HEALTH_CSV_PATH(self) -> Path:
        """
        Get the path to Apple Health CSV data file.

        Handles both Docker and local development environments by checking
        for the Docker-mounted path first, then falling back to the local path.

        Returns:
            Path: Absolute path to the apple_health.csv file.
        """
        # In Docker, data_pipeline is mounted at /app/data_pipeline
        docker_path = Path("/app/data_pipeline/data/apple_health.csv")
        if docker_path.exists():
            return docker_path
        # Navigate from backend/app/config.py to data_pipeline/data/apple_health.csv
        # backend/app/config.py -> backend/app -> backend -> health-data-aggregator
        base_path = Path(__file__).parent.parent.parent
        return base_path / "data_pipeline" / "data" / "apple_health.csv"

    @property
    def MFP_DIARY_TSV_PATH(self) -> Path:
        """
        Get the path to MyFitnessPal diary TSV data file.

        Handles both Docker and local development environments by checking
        for the Docker-mounted path first, then falling back to the local path.

        Returns:
            Path: Absolute path to the mfp-diaries-user1.tsv file.
        """
        # In Docker, data_pipeline is mounted at /app/data_pipeline
        docker_path = Path("/app/data_pipeline/data/mfp-diaries-user1.tsv")
        if docker_path.exists():
            return docker_path
        # Navigate from backend/app/config.py to data_pipeline/data
        base_path = Path(__file__).parent.parent.parent
        return base_path / "data_pipeline" / "data" / "mfp-diaries-user1.tsv"

    class Config:
        """Pydantic configuration for settings loading."""

        env_file = ".env"
        case_sensitive = True


@lru_cache
def get_settings() -> Settings:
    """
    Get the application settings instance.

    Uses LRU cache to ensure settings are loaded only once,
    providing a singleton-like pattern for configuration access.

    Returns:
        Settings: The cached application settings instance.
    """
    return Settings()


# Global settings instance for convenient import
settings = get_settings()
