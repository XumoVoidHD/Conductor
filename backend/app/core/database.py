"""SQLAlchemy engine and session factory."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from collections.abc import Generator
from typing import TypeVar

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings

T = TypeVar("T")

settings = get_settings()

engine = create_engine(
    settings.sqlalchemy_database_url,
    pool_pre_ping=True,
    echo=settings.debug,
)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    class_=Session,
)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


async def run_db(
    session_factory: sessionmaker[Session],
    fn: Callable[[Session], T],
) -> T:
    """Execute a short-lived synchronous DB block off the asyncio event loop."""

    def _exec() -> T:
        with session_factory() as db:
            return fn(db)

    return await asyncio.to_thread(_exec)
