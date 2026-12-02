"""Phase 11 fixtures require an explicitly named disposable PostgreSQL database."""
import os
import uuid

import fakeredis.aioredis
import httpx
import pytest
import pytest_asyncio
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.core.deps import get_async_redis, get_session_factory
from app.db.base import Base
from app.main import app


@pytest.fixture
def db_factory():
    url = os.environ.get('TEST_DATABASE_URL')
    if not url:
        pytest.fail('Set TEST_DATABASE_URL to a disposable PostgreSQL database (see docs/phase-11-testing.md)')
    schema = 'phase11_' + uuid.uuid4().hex
    admin = create_engine(url)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url)

    @event.listens_for(engine, 'connect')
    def search_path(connection, _):
        with connection.cursor() as cursor:
            cursor.execute(f'SET search_path TO "{schema}"')
        connection.commit()

    try:
        Base.metadata.create_all(engine)
        yield sessionmaker(bind=engine, expire_on_commit=False)
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest_asyncio.fixture
async def api(db_factory):
    def isolated_db():
        with db_factory() as db:
            yield db

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_db] = isolated_db
    app.dependency_overrides[get_session_factory] = lambda: db_factory
    app.dependency_overrides[get_async_redis] = lambda: redis
    try:
        # No lifespan: all database/Redis dependencies are supplied by isolated fixtures.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://test') as client:
            yield client, redis
    finally:
        app.dependency_overrides.clear()
        await redis.aclose()
