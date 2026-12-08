"""Phase 10: isolated ASGI/Redis tests and opt-in disposable PostgreSQL checks.

PHASE10_TEST_DATABASE=1 requires a disposable database, never the app database.
"""
import asyncio
import io
import json
import logging
import os
from pathlib import Path
import subprocess
import unittest
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.core.logging import RequestContextMiddleware
from app.core.errors import register_exception_handlers, BadRequestError, GatewayTimeoutError
from app.core.deps import get_current_user, get_session_factory
from app.db.models.audit_event import AuditEvent
from app.db.models.user import User, UserRole
from app.services.audit import audited
from shared.observability import SafeFormatter, request_id, user_id, node_id, log_context, dispatch_state


class ContextTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_headers_errors_and_thread_context(self):
        api = FastAPI()
        register_exception_handlers(api)
        seen = []
        @api.get('/context')
        async def context():
            before = request_id.get()
            await asyncio.sleep(0.01)
            seen.append((before, request_id.get(), await asyncio.to_thread(request_id.get)))
            return {'id': before}
        @api.get('/boom')
        async def boom():
            raise RuntimeError('do-not-log-this-secret')
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=RequestContextMiddleware(api), raise_app_exceptions=False), base_url='http://test')
        async with client:
            responses = await asyncio.gather(*(client.get('/context', headers={'X-Request-ID': f'req-{n}'}) for n in range(12)))
            self.assertEqual([r.headers['x-request-id'] for r in responses], [f'req-{n}' for n in range(12)])
            self.assertTrue(all(a == b == c for a, b, c in seen))
            for path, status in [('/boom', 500), ('/missing', 404)]:
                r = await client.get(path, headers={'X-Request-ID': 'error-id'})
                self.assertEqual(r.status_code, status)
                self.assertEqual(r.headers['x-request-id'], 'error-id')
            for invalid in ['', 'x' * 129, 'bad id', 'bad\nvalue']:
                r = await client.get('/context', headers={'X-Request-ID': invalid})
                self.assertEqual(uuid.UUID(r.headers['x-request-id']).version, 4)
        self.assertIsNone(request_id.get())
        self.assertIsNone(user_id.get())

    async def test_api_redis_conductor_propagation_and_reset(self):
        import redis.asyncio as redis
        from app.services.conductor_client import ConductorClient
        from conductor_node.service import process_command
        from conductor_node.schemas import ConductorEvent
        redis_client = redis.from_url(os.getenv('REDIS_URL', 'redis://127.0.0.1:6379/0'), decode_responses=True)
        service = ConductorClient(redis_client=redis_client)
        service._commands_key = 'phase10:' + uuid.uuid4().hex
        seen = []
        class Handler:
            def handle(self, cmd):
                seen.append((request_id.get(), user_id.get(), node_id.get(), cmd.correlation_id))
                if cmd.command == 'fail':
                    raise RuntimeError('arbitrary-secret')
                return ConductorEvent(cmd.correlation_id, cmd.command, 'ok', 'done')
        class Bus:
            def publish_event(self, event):
                pass
        try:
            async def send(n):
                with log_context(request=f'http-{n}', user=f'user-{n}'):
                    correlation = await service.enqueue(dict(command='stop', user_id=f'user-{n}', node_id=f'node-{n}'))
                    self.assertNotEqual(correlation, request_id.get())
            await asyncio.gather(*(send(n) for n in range(8)))
            for _ in range(8):
                raw = json.loads(await redis_client.rpop(service._commands_key))
                await asyncio.to_thread(process_command, raw, Bus(), Handler())
            self.assertEqual({x[0] for x in seen}, {f'http-{n}' for n in range(8)})
            for rid, uid, nid, _ in seen:
                self.assertEqual(rid[5:], uid[5:])
                self.assertEqual(uid[5:], nid[5:])
            with log_context(request='outer'):
                event, _ = process_command(dict(command='fail', request_id='inner'), Bus(), Handler())
                self.assertEqual(event.status, 'error')
                self.assertEqual(request_id.get(), 'outer')
            self.assertIsNone(request_id.get())
        finally:
            await redis_client.delete(service._commands_key)
            await redis_client.aclose()

    async def test_audited_failure_dispatched_and_scope(self):
        events = []
        async def fake_run(factory, fn):
            class DB:
                def add(self, row): events.append(row)
                def commit(self): pass
            return fn(DB())
        class Service:
            _user_pk = uuid.uuid4()
            _session_factory = None
            @audited('node.action', 'node')
            async def action(self, action, resource):
                if resource == 'denied': raise BadRequestError('denied')
                if resource == 'unknown':
                    dispatch_state.set('dispatched')
                    raise GatewayTimeoutError('timeout')
                return dict(node_id=resource)
        with patch('app.services.audit.run_db', fake_run):
            with log_context(request='audit-id'):
                for resource in ['denied', 'unknown']:
                    with self.assertRaises(Exception): await Service().action('stop', resource)
                await Service().action('stop', 'ok')
        self.assertEqual([r.outcome for r in events], ['failure', 'dispatched', 'success'])
        self.assertEqual({r.request_id for r in events}, {'audit-id'})
        self.assertIsNone(dispatch_state.get())
        self.assertIsNone(user_id.get())


    async def test_ambiguous_enqueue_is_not_a_confirmed_failure(self):
        from app.services.conductor_client import ConductorClient
        from redis.exceptions import TimeoutError
        from app.core.errors import ServiceUnavailableError
        class LostReply:
            async def lpush(self, *args):
                raise TimeoutError('write may have completed')
        token = dispatch_state.set(None)
        try:
            with self.assertRaises(ServiceUnavailableError):
                await ConductorClient(redis_client=LostReply()).enqueue({'command':'stop'})
            self.assertEqual(dispatch_state.get(), 'dispatched')
        finally:
            dispatch_state.reset(token)

    async def test_cancelled_dispatched_action_is_audited(self):
        events = []
        started = asyncio.Event()
        async def fake_run(factory, fn):
            class DB:
                def add(self, row): events.append(row)
                def commit(self): pass
            return fn(DB())
        class Service:
            _user_pk, _session_factory = uuid.uuid4(), None
            @audited('node.action', 'node')
            async def action(self, action, node):
                dispatch_state.set('dispatched')
                started.set()
                await asyncio.Future()
        with patch('app.services.audit.run_db', fake_run):
            with log_context(request='cancelled-request'):
                task = asyncio.create_task(Service().action('stop','pending-node'))
            await started.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError): await task
        self.assertEqual([(e.outcome,e.request_id) for e in events], [('dispatched','cancelled-request')])
        self.assertIsNone(dispatch_state.get())
        self.assertIsNone(request_id.get())


class ConductorRegressionTests(unittest.TestCase):
    def test_real_handler_failure_logs_safe_frames(self):
        from unittest.mock import Mock
        from conductor_node.handlers import CommandHandler
        from conductor_node.service import process_command
        registry, bus = Mock(), Mock()
        registry.get.side_effect = RuntimeError('unlabelled-private-secret')
        with self.assertLogs('conductor_node.handlers', level='ERROR') as captured:
            event, _ = process_command(dict(command='stop', node_id='node', request_id='handler-request'), bus, CommandHandler(registry))
        self.assertEqual(event.status, 'error')
        self.assertIsNotNone(captured.records[0].exc_info)
        formatted = SafeFormatter('json').format(captured.records[0])
        self.assertIn('RuntimeError', formatted)
        self.assertNotIn('unlabelled-private-secret', formatted)
        self.assertTrue(json.loads(formatted)['exception']['frames'])

    def test_command_path_reconciliation_recovers_once(self):
        from unittest.mock import Mock
        from conductor_node import service
        from conductor_node.schemas import ConductorEvent
        bus, handler = Mock(), Mock()
        bus.blocking_dequeue_command.side_effect = [dict(command='list'), dict(command='list'), StopIteration]
        handler.handle.return_value = ConductorEvent('test','list','ok','done')
        with patch.object(service,'RedisBus',return_value=bus), patch.object(service,'NodeRegistry'), patch.object(service,'CommandHandler',return_value=handler), patch.object(service,'NODE_RUNTIME','docker'), patch.object(service,'_try_reconcile_startup',return_value=(False,0)), patch.object(service,'reconcile_registry',return_value=0) as reconcile, patch.object(service,'configure_logging'):
            with self.assertRaises(StopIteration): service.run()
        self.assertEqual(reconcile.call_count,1)
        self.assertEqual(handler.handle.call_count,2)


class LogTests(unittest.TestCase):
    def test_cookie_header_and_uvicorn_access_redaction(self):
        from shared.observability import redact
        for value in ["Cookie: session=first-secret; conductor_refresh=second-secret", "Set-Cookie: session=first-secret; other=second-secret"]:
            self.assertNotIn('first-secret', redact(value))
            self.assertNotIn('second-secret', redact(value))
        record = logging.LogRecord('uvicorn.access', logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %s', ('host','GET','/logs?ticket=opaque-secret','1.1',200), None)
        self.assertNotIn('opaque-secret', SafeFormatter('json').format(record))

    def test_json_text_redaction_and_safe_exception_frames(self):
        for fmt in ['json', 'text']:
            stream = io.StringIO()
            handler = logging.StreamHandler(stream)
            handler.setFormatter(SafeFormatter(fmt))
            logger = logging.Logger('phase10')
            logger.addHandler(handler)
            with log_context(request='trace', user='actor', node='node'):
                try: raise ValueError('unlabelled-sensitive-content')
                except ValueError:
                    logger.warning('diagnostic: %s', ValueError('unlabelled-sensitive-content'))
                    logger.exception('redis://user:redis-secret@host password=pw-secret api_key=key-secret Authorization: Bearer bearer-secret\nnext')
            value = stream.getvalue()
            self.assertEqual(len(value.splitlines()), 2)
            for secret in ['redis-secret', 'pw-secret', 'key-secret', 'bearer-secret', 'unlabelled-sensitive-content']:
                self.assertNotIn(secret, value)
            self.assertIn('ValueError', value)
            if fmt == 'json':
                data = json.loads(value.splitlines()[1])
                self.assertEqual(data['request_id'], 'trace')
                self.assertEqual(data['user_id'], 'actor')
                self.assertEqual(data['node_id'], 'node')
                self.assertIn('frames', data['exception'])


@unittest.skipUnless(os.getenv('PHASE10_TEST_DATABASE') == '1', 'requires disposable PostgreSQL database')
class DatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.core.config import get_settings
        cls.engine = create_engine(get_settings().sqlalchemy_database_url)
        cls.factory = sessionmaker(cls.engine, expire_on_commit=False)
        cls.alembic('upgrade', 'head')

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    @classmethod
    def alembic(cls, *args):
        subprocess.run(['alembic', '-c', 'alembic.ini', *args], check=True, cwd=Path(__file__).resolve().parents[1], capture_output=True)

    def test_audit_auth_admin_pages_login_and_history(self):
        from app.api.v1.audit import router
        from app.services.auth_service import AuthService
        from app.schemas.auth import UserLoginRequest
        from app.core.security import hash_password
        from app.services.audit import append_event
        suffix = uuid.uuid4().hex[:8]
        a = User(username='a'+suffix, email=f'a{suffix}@example.com', password_hash=hash_password('test-password'))
        b = User(username='b'+suffix, email=f'b{suffix}@example.com', password_hash='unused')
        with self.factory() as db:
            db.add_all([a,b]); db.commit()
            with log_context(request='login-id'):
                AuthService(db).login(UserLoginRequest(username=a.username, password='test-password'))
                with self.assertRaises(Exception):
                    AuthService(db).login(UserLoginRequest(username=a.username, password='wrong-password'))
                append_event(db, user_id=b.id, action='node.delete', resource_type='node', resource_id='removed-node', outcome='success')
            db.refresh(a); db.refresh(b); db.expunge_all()
            ids = db.scalars(select(AuditEvent.id)).all()
            for statement in ['UPDATE audit_events SET outcome=outcome', 'DELETE FROM audit_events', 'TRUNCATE audit_events']:
                with self.assertRaises(Exception): db.execute(text(statement)); db.commit()
                db.rollback()
            self.assertEqual(ids, db.scalars(select(AuditEvent.id)).all())
        api = FastAPI(); register_exception_handlers(api); api.include_router(router, prefix='/api/v1')
        api.dependency_overrides[get_session_factory] = lambda: self.factory
        async def scenario():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url='http://test') as client:
                self.assertEqual((await client.get('/api/v1/audit')).status_code, 401)
                api.dependency_overrides[get_current_user] = lambda: a
                result = (await client.get('/api/v1/audit?limit=1')).json()
                self.assertEqual(result['total'], 2)
                second = (await client.get('/api/v1/audit?limit=1&offset=1')).json()
                self.assertNotEqual(result['items'][0]['id'], second['items'][0]['id'])
                all_rows = (await client.get('/api/v1/audit')).json()['items']
                self.assertEqual({r['user_id'] for r in all_rows}, {str(a.id)})
                self.assertEqual({r['outcome'] for r in all_rows}, {'success', 'failure'})
                self.assertEqual(all_rows, sorted(all_rows, key=lambda r:(r['created_at'],r['id'])))
                api.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=uuid.uuid4(), role=UserRole.ADMIN)
                self.assertGreaterEqual((await client.get('/api/v1/audit')).json()['total'], 3)
                self.assertEqual((await client.get('/api/v1/audit?limit=201')).status_code, 422)
                self.assertEqual((await client.delete('/api/v1/audit')).status_code, 405)
        asyncio.run(scenario())
        with self.factory() as db:
            db.delete(b); db.commit()
            self.assertIsNotNone(db.scalar(select(AuditEvent).where(AuditEvent.resource_id=='removed-node')))

    def test_node_mutations_and_deploy_replay_over_http_redis(self):
        import redis.asyncio as redis
        from app.api.v1.nodes import router
        from app.core.deps import get_async_redis
        from app.db.models.strategy import Strategy
        from app.services.dashboard_service import DashboardService
        from conductor_node.redis_bus import RedisBus
        from conductor_node.schemas import ConductorEvent
        from conductor_node.service import process_command
        suffix = uuid.uuid4().hex
        actor = User(username='control'+suffix[:8], email=f'{suffix}@example.com', password_hash='unused', trading_nodes=3)
        slug, nid = 'test'+suffix, 'node-'+suffix
        with self.factory() as db:
            db.add(actor); db.flush()
            db.add(Strategy(slug=slug, name='fixture', module='fixture', class_name='Test', config_class='TestConfig', source_path='fixture.py', default_config={}, config_schema={"version": 1, "type": "object", "properties": {}, "required": [], "additionalProperties": False}, created_by_user_id=actor.id, is_global=False))
            db.commit()
        api = FastAPI(); register_exception_handlers(api); api.include_router(router, prefix='/api/v1')
        api.dependency_overrides[get_current_user] = lambda: actor
        api.dependency_overrides[get_session_factory] = lambda: self.factory
        seen = []
        class Handler:
            def handle(self, cmd):
                seen.append((cmd.command, request_id.get(), cmd.request_id, cmd.correlation_id))
                return ConductorEvent(cmd.correlation_id, cmd.command, 'ok', 'fixture completed', node_id=nid,
                                      data={'runtime':'docker', 'status':'Stopped'})
        async def scenario():
            client = redis.from_url(os.environ['REDIS_URL'], decode_responses=True)
            api.dependency_overrides[get_async_redis] = lambda: client
            bus = RedisBus(url=os.environ['REDIS_URL'], commands_key='test-cmd:'+suffix, events_key='test-events:'+suffix, reply_key_prefix='test-reply:'+suffix)
            settings = __import__('app.core.config', fromlist=['get_settings']).get_settings()
            with patch.object(settings, 'conductor_commands_key', 'test-cmd:'+suffix), patch.object(settings, 'conductor_reply_key_prefix', 'test-reply:'+suffix), patch.object(settings, 'rate_limit_enabled', False), patch.object(DashboardService, '_resolve_deploy_broker_and_mode', return_value=({'adapter':'bybit','config':{'fixture':True}}, 'paper')):
                async def worker():
                    for _ in range(5):
                        raw = await asyncio.to_thread(bus.blocking_dequeue_command, 5)
                        self.assertIsNotNone(raw)
                        await asyncio.to_thread(process_command, raw, bus, Handler())
                worker_task = asyncio.create_task(worker())
                try:
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=RequestContextMiddleware(api)), base_url='http://test') as http:
                        headers = {'Idempotency-Key':'fixture-'+suffix, 'X-Request-ID':'deploy-trace'}
                        first = await http.post('/api/v1/nodes', json={'strategy_id':slug, 'mode':'paper'}, headers=headers)
                        self.assertEqual(first.status_code, 201, first.text)
                        second = await http.post('/api/v1/nodes', json={'strategy_id':slug, 'mode':'paper'}, headers={**headers, 'X-Request-ID':'replay-trace'})
                        self.assertEqual(first.json(), second.json())
                        self.assertEqual(second.headers['x-request-id'], 'replay-trace')
                        for action in ['run', 'halt', 'stop']:
                            response = await http.post(f'/api/v1/nodes/{nid}/{action}', headers={'X-Request-ID':action+'-trace'})
                            self.assertEqual(response.status_code, 200, response.text)
                        response = await http.delete(f'/api/v1/nodes/{nid}', headers={'X-Request-ID':'delete-trace'})
                        self.assertEqual(response.status_code, 200, response.text)
                        denied = await http.post('/api/v1/nodes/other-user-node/run', headers={'X-Request-ID':'denied-trace'})
                        self.assertEqual(denied.status_code, 404)
                    await worker_task
                finally:
                    if not worker_task.done():
                        worker_task.cancel()
                        await asyncio.gather(worker_task, return_exceptions=True)
                    bus._client.close()
                    await client.aclose()
        asyncio.run(scenario())
        self.assertEqual([x[0] for x in seen], ['deploy', 'run', 'halt', 'stop', 'delete'])
        self.assertTrue(all(rid == propagated and rid != correlation for _, rid, propagated, correlation in seen))
        with self.factory() as db:
            events = db.scalars(select(AuditEvent).where(AuditEvent.user_id==actor.id)).all()
            successes = [e for e in events if e.outcome=='success']
            self.assertEqual(len(successes), 5)
            self.assertEqual({e.resource_id for e in successes}, {nid})
            self.assertEqual({e.request_id for e in events}, {'deploy-trace','run-trace','halt-trace','stop-trace','delete-trace','denied-trace'})
            self.assertEqual([e.outcome for e in events if e.request_id=='denied-trace'], ['failure'])

    def test_strategy_registration_grant_outcomes_and_noop_replay(self):
        from app.services.dashboard_service import DashboardService
        from shared.artifacts import ArtifactLocation
        suffix = uuid.uuid4().hex
        a = User(username='owner'+suffix[:8], email=f'owner{suffix}@example.com', password_hash='unused')
        b = User(username='guest'+suffix[:8], email=f'guest{suffix}@example.com', password_hash='unused')
        with self.factory() as db:
            db.add_all([a,b]); db.commit()
        discovered = SimpleNamespace(slug='fixture'+suffix, name='Fixture', description='fixture', module='fixture', class_name='Fixture', config_class='Config', default_config={}, config_schema={"version": 1, "type": "object", "properties": {}, "required": [], "additionalProperties": False}, requires_market_data=False, source_url='local://strategies', source_path='fixture.py', source_uri='local://strategies/fixture.py')
        async def scenario():
            owner = DashboardService(a, session_factory=self.factory)
            guest = DashboardService(b, session_factory=self.factory)
            try:
                with patch('app.services.strategy_discovery.discover_strategy_from_location', return_value=discovered):
                    with log_context(request='register-trace'):
                        await owner.register_strategy_from_location(ArtifactLocation.from_parts('local://strategies', 'fixture.py'))
                with log_context(request='grant-trace'):
                    await owner.grant_strategy_access(discovered.slug, b.username)
                with log_context(request='grant-replay'):
                    await owner.grant_strategy_access(discovered.slug, b.username)
                with log_context(request='denied-grant'):
                    with self.assertRaises(Exception):
                        await guest.grant_strategy_access(discovered.slug, a.username)
            finally:
                await owner.aclose(); await guest.aclose()
        asyncio.run(scenario())
        with self.factory() as db:
            events = db.scalars(select(AuditEvent).where(AuditEvent.user_id.in_([a.id,b.id]))).all()
            self.assertEqual({(e.action,e.outcome,e.request_id) for e in events}, {
                ('strategy.register','success','register-trace'),
                ('strategy.grant_access','success','grant-trace'),
                ('strategy.grant_access','failure','denied-grant')})

    def test_z_migration_round_trip(self):
        self.alembic('downgrade', '006_broker_profiles_and_modes')
        with self.engine.connect() as conn:
            self.assertIsNone(conn.scalar(text("SELECT to_regclass('audit_events')")))
        self.alembic('upgrade', 'head')
        with self.engine.connect() as conn:
            self.assertIsNotNone(conn.scalar(text("SELECT to_regclass('audit_events')")))
