"""Application settings loaded from environment variables."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings
from pydantic_settings import SettingsConfigDict

# backend/app/core/config.py → backend/
BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Conductor API"
    environment: str = Field(default="development", alias="ENVIRONMENT")
    debug: bool = Field(default=False, alias="DEBUG")
    api_v1_prefix: str = "/api/v1"
    log_format: Literal["json", "text"] = Field(default="text", alias="LOG_FORMAT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    cors_origins: str = Field(
        default=(
            "http://127.0.0.1:5500,http://localhost:5500,"
            "http://127.0.0.1:3000,http://localhost:3000,"
            "https://monolith.tail934291.ts.net:5500,https://monolith.tail934291.ts.net"
        ),
        alias="CORS_ORIGINS",
    )

    # Database
    postgres_host: str = Field(default="127.0.0.1", alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, alias="POSTGRES_PORT")
    postgres_user: str = Field(default="conductor", alias="POSTGRES_USER")
    postgres_password: str = Field(default="conductor", alias="POSTGRES_PASSWORD")
    postgres_db: str = Field(default="conductor", alias="POSTGRES_DB")
    database_url: str | None = Field(default=None, alias="DATABASE_URL")

    # JWT (login later)
    secret_key: str = Field(default="change-me-in-production", alias="SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(
        default=15,
        alias="ACCESS_TOKEN_EXPIRE_MINUTES",
    )
    refresh_token_expire_days: int = Field(
        default=14,
        alias="REFRESH_TOKEN_EXPIRE_DAYS",
    )
    refresh_cookie_name: str = Field(
        default="conductor_refresh",
        alias="REFRESH_COOKIE_NAME",
    )
    cookie_secure: bool = Field(default=True, alias="COOKIE_SECURE")
    cookie_samesite: Literal["lax", "strict", "none"] = Field(
        default="lax",
        alias="COOKIE_SAMESITE",
    )
    ws_ticket_ttl_sec: int = Field(
        default=30,
        alias="WS_TICKET_TTL_SEC",
    )

    # Conductor control plane (Redis)
    redis_url: str = Field(default="redis://127.0.0.1:6379/0", alias="REDIS_URL")
    conductor_commands_key: str = Field(
        default="conductor:commands",
        alias="CONDUCTOR_COMMANDS_KEY",
    )
    conductor_events_key: str = Field(
        default="conductor:events",
        alias="CONDUCTOR_EVENTS_KEY",
    )
    conductor_reply_key_prefix: str = Field(
        default="conductor:reply",
        alias="CONDUCTOR_REPLY_KEY_PREFIX",
    )
    dashboard_user_id: str = Field(default="dashboard", alias="DASHBOARD_USER_ID")
    conductor_event_timeout_sec: float = Field(
        default=20.0,
        alias="CONDUCTOR_EVENT_TIMEOUT_SEC",
    )
    observe_events_stream: str = Field(
        default="observe:events",
        alias="OBSERVE_EVENTS_STREAM",
    )

    # Rate limiting & idempotency
    rate_limit_enabled: bool = Field(default=True, alias="RATE_LIMIT_ENABLED")
    rate_limit_auth_per_min: int = Field(default=10, alias="RATE_LIMIT_AUTH_PER_MIN")
    rate_limit_deploy_per_min: int = Field(default=5, alias="RATE_LIMIT_DEPLOY_PER_MIN")
    trusted_proxy_ips: str = Field(
        default="127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8",
        alias="TRUSTED_PROXY_IPS",
    )
    idempotency_ttl_sec: int = Field(default=300, alias="IDEMPOTENCY_TTL_SEC")
    idempotency_in_flight_ttl_sec: int = Field(
        default=60,
        alias="IDEMPOTENCY_IN_FLIGHT_TTL_SEC",
    )

    # Broker credential vault (Fernet symmetric key)
    broker_vault_key: str = Field(default="", alias="BROKER_VAULT_KEY")

    # Default Bybit deploy credentials (from env — not from browser)
    bybit_environment: str = Field(default="testnet", alias="BYBIT_ENVIRONMENT")
    bybit_api_key: str = Field(default="", alias="BYBIT_API_KEY")
    bybit_api_secret: str = Field(default="", alias="BYBIT_API_SECRET")
    bybit_testnet_api_key: str = Field(default="", alias="BYBIT_TESTNET_API_KEY")
    bybit_testnet_api_secret: str = Field(default="", alias="BYBIT_TESTNET_API_SECRET")
    bybit_product_type: str = Field(default="linear", alias="BYBIT_PRODUCT_TYPE")
    bybit_instrument_id: str = Field(
        default="BTCUSDT-LINEAR.BYBIT",
        alias="BYBIT_INSTRUMENT_ID",
    )

    # Trading-node container resize bounds (CPU cores, RAM MB, PIDs limit)
    trading_node_min_cpu_cores: float = Field(
        default=0.25,
        alias="TRADING_NODE_MIN_CPU_CORES",
    )
    trading_node_max_cpu_cores: float = Field(
        default=2.0,
        alias="TRADING_NODE_MAX_CPU_CORES",
    )
    trading_node_min_memory_mb: int = Field(
        default=256,
        alias="TRADING_NODE_MIN_MEMORY_MB",
    )
    trading_node_max_memory_mb: int = Field(
        default=4096,
        alias="TRADING_NODE_MAX_MEMORY_MB",
    )
    trading_node_min_pids_limit: int = Field(
        default=64,
        alias="TRADING_NODE_MIN_PIDS_LIMIT",
    )
    trading_node_max_pids_limit: int = Field(
        default=1024,
        alias="TRADING_NODE_MAX_PIDS_LIMIT",
    )

    # Account equity curve sampling & retention
    equity_sample_interval_sec: int = Field(
        default=60,
        alias="EQUITY_SAMPLE_INTERVAL_SEC",
    )
    equity_snapshot_retention_days: int = Field(
        default=90,
        alias="EQUITY_SNAPSHOT_RETENTION_DAYS",
    )

    def bybit_credentials(self) -> tuple[str, str]:
        env = self.bybit_environment.lower()
        if env == "testnet":
            key = self.bybit_testnet_api_key or self.bybit_api_key
            secret = self.bybit_testnet_api_secret or self.bybit_api_secret
        else:
            key = self.bybit_api_key
            secret = self.bybit_api_secret
        return key, secret

    def validate_production_secrets(self) -> None:
        if self.environment.strip().lower() not in {"development", "dev", "test", "testing"}:
            if (
                self.secret_key == "change-me-in-production"
                or len(self.secret_key.strip()) < 32
            ):
                raise RuntimeError(
                    "SECRET_KEY must be set to a strong secret (>= 32 characters) outside development.",
                )
            from app.core.crypto import resolve_fernet_key

            if not self.broker_vault_key.strip():
                raise RuntimeError(
                    "BROKER_VAULT_KEY must be set to a valid Fernet key outside development.",
                )
            try:
                resolve_fernet_key(
                    self.broker_vault_key,
                    environment=self.environment,
                    secret_key=self.secret_key,
                )
            except ValueError as exc:
                raise RuntimeError(str(exc)) from exc

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
