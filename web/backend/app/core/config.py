
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict



def normalize_asyncpg_url(url: str) -> str:
    """
    Normalize Neon PostgreSQL URLs for SQLAlchemy's asyncpg dialect.
    """
    parsed = urlsplit(url)

    scheme = parsed.scheme
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"

    query = dict(parse_qsl(parsed.query, keep_blank_values=True))

    # Convert libpq SSL parameter to asyncpg SSL parameter.
    sslmode = query.pop("sslmode", None)
    if sslmode and "ssl" not in query:
        query["ssl"] = sslmode

    # asyncpg does not support PostgreSQL libpq channel_binding.
    query.pop("channel_binding", None)

    # Disable prepared statement caching for Neon pooler compatibility.
    query["prepared_statement_cache_size"] = "0"

    return urlunsplit(
        (
            scheme,
            parsed.netloc,
            parsed.path,
            urlencode(query),
            parsed.fragment,
        )
    )



class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "RouteCraft API"
    environment: str = "development"

    # Pooled connection for API and worker.
    database_url: str = (
        "postgresql+asyncpg://routecraft:routecraft@localhost:5432/routecraft"
    )

    # Direct connection for Alembic migrations.
    database_url_unpooled: str | None = None

    database_pool_size: int = Field(default=3, ge=1, le=20)
    database_max_overflow: int = Field(default=0, ge=0, le=10)
    database_pool_timeout_seconds: int = Field(default=30, ge=1, le=120)
    database_pool_recycle_seconds: int = Field(
        default=1800, ge=60, le=86400
    )

    # Set to zero when using Neon pooled connections.
    database_statement_cache_size: int = Field(
        default=0, ge=0, le=1000
    )

    graph_storage_dir: Path = Path("/tmp/routecraft")
    geofabrik_index_url: str = "https://download.geofabrik.de/index-v1.json"

    region_buffer_km: float = 5.0
    graph_refresh_days: int = 7
    max_ingestion_download_bytes: int = 8 * 1024**3
    ingestion_timeout_seconds: int = 1800
    optimization_timeout_seconds: int = 600

    job_poll_min_seconds: float = Field(default=1.0, ge=0.1, le=30)
    job_poll_max_seconds: float = Field(default=10.0, ge=1, le=120)
    job_lease_seconds: int = Field(default=900, ge=60, le=7200)
    job_max_attempts: int = Field(default=2, ge=1, le=5)

    native_library_path: str | None = None
    max_customers_per_optimization: int = 5000

    cors_origins: list[str] = ["http://localhost:3000"]

    jwt_secret_key: str = Field(
        default="development-only-change-this-secret-before-deploying",
        min_length=32,
    )
    access_token_minutes: int = Field(default=60, ge=5, le=1440)

    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_storage_bucket: str = "routecraft-graphs"

    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None

    @model_validator(mode="after")
    def validate_and_normalize_settings(self):
        # Normalize pooled URL.
        self.database_url = normalize_asyncpg_url(self.database_url)

        # Normalize direct URL when supplied.
        if self.database_url_unpooled:
            self.database_url_unpooled = normalize_asyncpg_url(
                self.database_url_unpooled
            )

        if bool(self.supabase_url) != bool(self.supabase_service_role_key):
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured together.")

        # Enforce production JWT secret.
        if (
            self.environment.lower() == "production"
            and self.jwt_secret_key.startswith("development-only")
        ):
            raise ValueError(
                "JWT_SECRET_KEY must be replaced before production deployment."
            )

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
