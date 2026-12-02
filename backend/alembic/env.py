"""Alembic environment — uses app Settings for DATABASE_URL."""
from __future__ import annotations

from logging.config import fileConfig

from app.db.models.audit_event import AuditEvent
from alembic import context
from sqlalchemy import engine_from_config
from sqlalchemy import pool

from app.core.config import get_settings
from app.db.base import Base
from app.db.models.backtest_job import BacktestJob  # noqa: F401 — register metadata
from app.db.models.broker_profile import BrokerProfile  # noqa: F401 — register metadata
from app.db.models.refresh_token import RefreshToken  # noqa: F401 — register metadata
from app.db.models.strategy import Strategy  # noqa: F401 — register metadata
from app.db.models.strategy import StrategyAccess  # noqa: F401 — register metadata
from app.db.models.trading_node import TradingNode  # noqa: F401 — register metadata
from app.db.models.user import User  # noqa: F401 — register metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.sqlalchemy_database_url)


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
