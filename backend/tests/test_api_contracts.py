"""HTTP contracts through real routers, JWT auth, repositories and service logic."""
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.core.errors import QuotaExceededError
from app.core.ws_auth import consume_ws_ticket
from app.db.models import User, Strategy, TradingNode
from app.services.dashboard_service import DashboardService
from app.services.conductor_client import ConductorClient

pytestmark = pytest.mark.asyncio


async def account(client, name):
    payload = dict(username=name, email=f'{name}@example.com', password='test-password-123')
    response = await client.post('/api/v1/auth/register', json=payload)
    assert response.status_code == 201, response.text
    login = await client.post('/api/v1/auth/login', json={k: payload[k] for k in ('username', 'password')})
    assert login.status_code == 200, login.text
    return response.json(), {'Authorization': 'Bearer ' + login.json()['access_token']}


def seed(factory, user_id, count=1):
    with factory() as db:
        strategy = Strategy(slug='private', name='Private', module='fixture', class_name='Fixture', config_class='FixtureConfig', source_path='fixture.py', default_config={}, config_schema={"version": 1, "type": "object", "properties": {}, "required": [], "additionalProperties": False}, created_by_user_id=uuid.UUID(user_id), is_global=False)
        db.add(strategy)
        db.flush()
        for i in range(count):
            db.add(TradingNode(node_id=f'node-{i}', user_id=uuid.UUID(user_id), strategy_id=strategy.id, strategy_slug='private', strategy_name='Private', strategy_module='fixture', strategy_class_name='Fixture', strategy_config={}, status='Stopped', control_host='invalid.test', control_port=9000))
        db.commit()


async def test_auth_errors_and_single_use_ticket(api, db_factory):
    client, redis = api
    user, headers = await account(client, 'alice')
    assert 'password' not in str(user)
    duplicate = await client.post('/api/v1/auth/register', json=dict(username='alice', email='other@example.com', password='test-password-123'))
    assert duplicate.status_code == 409
    duplicate_email = await client.post('/api/v1/auth/register', json=dict(username='other', email='alice@example.com', password='test-password-123'))
    assert duplicate_email.status_code == 409
    invalid = await client.post('/api/v1/auth/login', json=dict(username='alice', password='wrong-password'))
    assert invalid.status_code == 401
    for response in (duplicate, invalid, await client.get('/api/v1/auth/me')):
        assert {'detail', 'code', 'meta'} <= response.json().keys()
        assert response.headers['x-request-id']
    assert (await client.get('/api/v1/auth/me', headers=headers)).json()['id'] == user['id']
    assert (await client.get('/api/v1/auth/me', headers={'Authorization': 'Bearer invalid'})).status_code == 401
    seed(db_factory, user['id'])
    result = await client.post('/api/v1/auth/ws-ticket', json={'node_id': 'node-0'}, headers=headers)
    assert result.status_code == 201, result.text
    ticket = result.json()['ticket']
    assert await redis.ttl('ws:ticket:' + ticket) > 0
    assert await consume_ws_ticket(redis, ticket) == (uuid.UUID(user['id']), 'node-0')
    assert await consume_ws_ticket(redis, ticket) is None
    _, other = await account(client, 'bob')
    assert (await client.post('/api/v1/auth/ws-ticket', json={'node_id': 'node-0'}, headers=other)).status_code == 404


async def test_tenant_node_actions_strategy_access_and_pagination(api, db_factory):
    client, _ = api
    owner, a = await account(client, 'alice')
    _, b = await account(client, 'bob')
    seed(db_factory, owner['id'], count=2)
    with patch.object(ConductorClient, 'enqueue_and_wait', new_callable=AsyncMock) as dispatch:
        for action in ('run', 'stop'):
            assert (await client.post('/api/v1/nodes/node-0/' + action, headers=b)).status_code == 404
        assert (await client.delete('/api/v1/nodes/node-0', headers=b)).status_code == 404
        assert (await client.get('/api/v1/nodes/node-0/snapshot', headers=b)).status_code == 404
        assert (await client.post('/api/v1/nodes', json={'strategy_id': 'private', 'mode': 'paper'}, headers=b)).status_code == 404
        dispatch.assert_not_awaited()
    assert (await client.get('/api/v1/strategies', headers=b)).json()['total'] == 0
    assert (await client.post('/api/v1/strategies/private/access', json={'username': 'alice'}, headers=b)).status_code == 403
    for _ in range(2):
        assert (await client.post('/api/v1/strategies/private/access', json={'username': 'bob'}, headers=a)).status_code == 201
    assert (await client.get('/api/v1/strategies', headers=b)).json()['total'] == 1
    with patch.object(DashboardService, '_live_nodes_by_id', new_callable=AsyncMock, return_value={}):
        first = (await client.get('/api/v1/nodes?limit=1', headers=a)).json()
        second = (await client.get('/api/v1/nodes?limit=1&offset=1', headers=a)).json()
        assert first['total'] == 2 and first['has_more'] is True
        assert first['items'][0]['node_id'] != second['items'][0]['node_id']
        assert second['has_more'] is False
        assert (await client.get('/api/v1/nodes', headers=b)).json()['total'] == 0
    for query in ('limit=0', 'limit=201', 'offset=-1'):
        assert (await client.get('/api/v1/nodes?' + query, headers=a)).status_code == 422


async def test_stopped_quota_delete_and_node_gone(api, db_factory):
    client, _ = api
    owner, headers = await account(client, 'alice')
    seed(db_factory, owner['id'], count=2)
    with db_factory() as db:
        user = db.get(User, uuid.UUID(owner['id']))
        service = DashboardService(user, session_factory=db_factory)
        with pytest.raises(QuotaExceededError):
            service._assert_node_quota(db)
    response = await client.post('/api/v1/nodes', headers=headers, json={'strategy_id': 'private', 'mode': 'paper'})
    assert response.status_code == 409, response.text
    with patch.object(ConductorClient, 'enqueue_and_wait', new_callable=AsyncMock) as dispatch:
        dispatch.return_value = dict(status='ok', message='deleted', node_id='node-0', data={})
        assert (await client.delete('/api/v1/nodes/node-0', headers=headers)).status_code == 200
        with db_factory() as db:
            service._assert_node_quota(db)
        dispatch.return_value = dict(status='error', message='node node-1 not found', data={})
        gone = await client.post('/api/v1/nodes/node-1/run', headers=headers)
        assert gone.status_code == 410, gone.text
        assert gone.json()['meta']['node_count'] == 0
    with db_factory() as db:
        assert all(row.deleted_at for row in db.scalars(select(TradingNode)))
        service._assert_node_quota(db)
    await service.aclose()


async def test_idempotency_replay_conflict_and_user_scope(api):
    import os
    import redis.asyncio as redis
    from app.core.deps import get_async_redis
    from app.main import app
    client, _ = api
    _, a = await account(client, 'alice')
    _, b = await account(client, 'bob')
    real = redis.from_url(os.environ['REDIS_URL'], decode_responses=True)
    app.dependency_overrides[get_async_redis] = lambda: real
    key = 'phase11-' + uuid.uuid4().hex
    try:
        with patch.object(DashboardService, 'deploy_strategy', new_callable=AsyncMock, return_value=dict(status='ok', message='deployed', node_id='fixture', data={})) as deploy:
            payload = {'strategy_id': 'fixture', 'mode': 'paper'}
            headers = {**a, 'Idempotency-Key': key}
            first = await client.post('/api/v1/nodes', json=payload, headers=headers)
            assert first.status_code == 201, first.text
            replay = await client.post('/api/v1/nodes', json=payload, headers=headers)
            assert replay.json() == first.json()
            assert deploy.await_count == 1
            conflict = await client.post('/api/v1/nodes', json={**payload, 'config': {'period': 99}}, headers=headers)
            assert conflict.status_code == 409, conflict.text
            assert deploy.await_count == 1
            other = await client.post('/api/v1/nodes', json=payload, headers={**b, 'Idempotency-Key': key})
            assert other.status_code == 201, other.text
            assert deploy.await_count == 2
    finally:
        await real.aclose()


async def test_refresh_rotation_logout_and_database_isolation(api):
    from app.core.config import get_settings
    client, _ = api
    # Fail immediately if any auth endpoint reaches the global application DB.
    with patch('app.core.database.SessionLocal', side_effect=AssertionError('application database accessed')) as global_db:
        owner, _ = await account(client, 'alice')
        cookie_name = get_settings().refresh_cookie_name
        original = client.cookies.get(cookie_name)
        assert original
        refresh = await client.post('/api/v1/auth/refresh')
        assert refresh.status_code == 200, refresh.text
        rotated = client.cookies.get(cookie_name)
        assert rotated and rotated != original
        me = await client.get('/api/v1/auth/me', headers={'Authorization': 'Bearer ' + refresh.json()['access_token']})
        assert me.status_code == 200 and me.json()['id'] == owner['id']
        assert (await client.post('/api/v1/auth/logout')).status_code == 200
        assert client.cookies.get(cookie_name) is None
        # Replaying the logged-out refresh token must stay revoked.
        revoked = await client.post('/api/v1/auth/refresh', headers={'Cookie': f'{cookie_name}={rotated}'})
        assert revoked.status_code == 401, revoked.text
        assert (await client.post('/api/v1/auth/logout')).status_code == 200
        global_db.assert_not_called()
