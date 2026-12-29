from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "RouteCraft API"
    environment: str = "development"
    database_url: str = "postgresql+asyncpg://routecraft:routecraft@localhost:5432/routecraft"
    redis_url: str = "redis://localhost:6379/0"
    graph_storage_dir: Path = Path("/data/graphs")
    geofabrik_index_url: str = "https://download.geofabrik.de/index-v1.json"
    region_buffer_km: float = 5.0
    graph_refresh_days: int = 7
    max_ingestion_download_bytes: int = 8 * 1024**3
    ingestion_timeout_seconds: int = 1800
    optimization_timeout_seconds: int = 600
    ingestion_queue_name: str = "routecraft:ingestion"
    optimization_queue_name: str = "routecraft:optimization"
    native_library_path: str | None = None
    max_customers_per_optimization: int = 5000
    cors_origins: list[str] = ["http://localhost:3000"]
    jwt_secret_key: str = Field(
        default="development-only-change-this-secret-before-deploying",
        min_length=32,
    )
    access_token_minutes: int = Field(default=60, ge=5, le=1440)
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None

    @model_validator(mode="after")
    def require_production_secret(self):
        if self.environment.lower() == "production" and self.jwt_secret_key.startswith("development-only"):
            raise ValueError("JWT_SECRET_KEY must be replaced before production deployment.")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
