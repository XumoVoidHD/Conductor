"""Phase 9 regressions. Run with PYTHONPATH=backend:. python -m unittest discover -s backend/tests.

Set PHASE9_TEST_DATABASE=1 to include PostgreSQL integration checks. These create
and remove a unique test schema in the configured database, leaving app rows alone.
"""
import asyncio
import json
import os
import unittest
import uuid
from types import SimpleNamespace

from pydantic import ValidationError
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.crypto import decrypt_credentials, encrypt_credentials, mask_credentials, resolve_fernet_key
from app.core.errors import BadRequestError, NotFoundError
from app.db.base import Base
from app.db.models import BacktestJob, BrokerProfile, Strategy, User
from app.schemas.backtest import BacktestCreateRequest
from app.schemas.broker import BrokerProfileCreateRequest
from app.services.backtest_service import BacktestService
from app.services.broker_service import BrokerService
from app.services.dashboard_service import DashboardService

CONTRACTS = [{"secType": "STK", "symbol": "AAPL", "exchange": "SMART", "currency": "USD"}]


def ib_credentials(account="DU12345", port=4002):
    return dict(account_id=account, ibg_host="gateway", ibg_port=port, ibg_client_id=1)


class VaultSafetyTests(unittest.TestCase):
    def test_nested_and_list_secrets_are_masked_without_mutation(self):
        original = {"token": {"value": "sensitive-value"}, "connections": [{"password": "sensitive-password", "host": "gateway"}], "secret": ["sensitive-item"]}
        masked = mask_credentials(original)
        self.assertEqual(masked["token"]["value"], "****alue")
        self.assertEqual(masked["connections"][0]["password"], "****word")
        self.assertEqual(masked["connections"][0]["host"], "gateway")
        self.assertEqual(masked["secret"], ["****item"])
        self.assertEqual(original["token"]["value"], "sensitive-value")

    def test_production_vault_fails_closed(self):
        with self.assertRaises(RuntimeError):
            resolve_fernet_key("", environment="production", secret_key="test")

    def test_unknown_credentials_and_metadata_rejected(self):
        for field in ("gateway_network", "extra_hosts", "load_contracts", "token"):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                BrokerProfileCreateRequest(label="ib", adapter="interactive_brokers", environment="paper", credentials={**ib_credentials(), field: "injected"})
        with self.assertRaises(ValidationError):
            BrokerProfileCreateRequest(label="ib", adapter="interactive_brokers", environment="paper", credentials=ib_credentials(), metadata={"gateway_network": "injected"})

    def test_ibkr_profile_port_and_account_safety(self):
        for env, account, ports in (("paper", "DU12345", (4001, 7496)), ("live", "U12345", (4002, 7497))):
            for port in ports:
                with self.subTest(env=env, port=port), self.assertRaises(ValidationError):
                    BrokerProfileCreateRequest(label="ib", adapter="interactive_brokers", environment=env, credentials=ib_credentials(account, port))
        for env, account, port in (("paper", "U12345", 4002), ("live", "DU12345", 4001)):
            with self.subTest(env=env, account=account), self.assertRaises(ValidationError):
                BrokerProfileCreateRequest(label="ib", adapter="interactive_brokers", environment=env, credentials=ib_credentials(account, port))
        for env, account, port in (("paper", "DU12345", 4002), ("paper", "DF12345", 7497), ("live", "U12345", 4001)):
            BrokerProfileCreateRequest(label="ib", adapter="interactive_brokers", environment=env, credentials=ib_credentials(account, port))

    def test_legacy_ibkr_deploy_cannot_bypass_guards(self):
        service = object.__new__(DashboardService)
        service._settings = get_settings()
        def resolve(creds, mode="paper", env="paper"):
            profile = SimpleNamespace(id=uuid.uuid4(), adapter="interactive_brokers", environment=env, encrypted_credentials=encrypt_credentials(creds), metadata={"load_contracts": CONTRACTS})
            return service._resolve_deploy_broker_and_mode(profile=profile, mode=mode, strategy_config={}, requires_market_data=False)
        for creds in (ib_credentials(port=4001), ib_credentials(account="U12345")):
            with self.assertRaises(BadRequestError):
                resolve(creds)
        broker, mode = resolve({**ib_credentials(), "extra_hosts": {"bad": "1.2.3.4"}, "load_contracts": [{"bad": True}]})
        self.assertEqual(mode, "paper")
        self.assertNotIn("extra_hosts", broker["config"])
        self.assertEqual(broker["config"]["load_contracts"], CONTRACTS)
        with self.assertRaises(BadRequestError):
            resolve(ib_credentials("U12345", 4001), env="live")

    def test_binance_profile_validation_and_deploy_resolution(self):
        BrokerProfileCreateRequest(
            label="bn-futures",
            adapter="binance",
            environment="testnet",
            credentials={"api_key": "bn-key", "api_secret": "bn-secret"},
            metadata={"account_type": "USDT_FUTURES", "instrument_ids": ["BTCUSDT-PERP.BINANCE"]},
        )
        with self.assertRaises(ValidationError):
            BrokerProfileCreateRequest(
                label="bn-bad-acct",
                adapter="binance",
                environment="testnet",
                credentials={"api_key": "bn-key", "api_secret": "bn-secret"},
                metadata={"account_type": "invalid_type"},
            )
        service = object.__new__(DashboardService)
        service._settings = get_settings()
        profile = SimpleNamespace(
            id=uuid.uuid4(),
            adapter="binance",
            environment="testnet",
            encrypted_credentials=encrypt_credentials({"api_key": "bn-key", "api_secret": "bn-secret"}),
            metadata={"account_type": "spot"},
        )
        strategy_cfg: dict = {}
        broker, mode = service._resolve_deploy_broker_and_mode(
            profile=profile,
            mode="paper",
            strategy_config=strategy_cfg,
            requires_market_data=True,
        )
        self.assertEqual(mode, "paper")
        self.assertEqual(broker["adapter"], "binance")
        self.assertEqual(broker["config"]["environment"], "testnet")
        self.assertEqual(broker["config"]["account_type"], "spot")
        self.assertEqual(broker["config"]["instrument_ids"], ["BTCUSDT.BINANCE"])
        self.assertEqual(strategy_cfg["instrument_id"], "BTCUSDT.BINANCE")
        with self.assertRaises(BadRequestError):
            service._resolve_deploy_broker_and_mode(
                profile=profile,
                mode="live",
                strategy_config={},
                requires_market_data=False,
            )


@unittest.skipUnless(os.getenv("PHASE9_TEST_DATABASE") == "1", "requires opt-in PostgreSQL test schema")
class PostgresIntegrationTests(unittest.TestCase):
    def test_vault_ownership_and_queued_backtests(self):
        schema = "phase9_test_" + uuid.uuid4().hex
        admin = create_engine(get_settings().sqlalchemy_database_url)
        with admin.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_engine(get_settings().sqlalchemy_database_url)
        @event.listens_for(engine, "connect")
        def search_path(connection, _):
            with connection.cursor() as cursor:
                cursor.execute(f'SET search_path TO "{schema}"')
            connection.commit()
        try:
            Base.metadata.create_all(engine)
            factory = sessionmaker(bind=engine, expire_on_commit=False)
            with factory() as db:
                a = User(username="user_a", email="a@example.com", password_hash="unused")
                b = User(username="user_b", email="b@example.com", password_hash="unused")
                db.add_all([a, b])
                db.flush()
                strategy = Strategy(slug="private", name="Private", module="test", class_name="Test", config_class="Config", source_path="test.py", default_config={"period": 10}, config_schema={"version": 1, "type": "object", "properties": {"period": {"type": "integer"}}, "required": []}, created_by_user_id=a.id, is_global=False)
                db.add(strategy)
                db.add(Strategy(slug="global", name="Global", module="test", class_name="Test", config_class="Config", source_path="test.py", default_config={}, config_schema={"version": 1, "type": "object", "properties": {}, "required": []}, is_global=True))
                db.commit()
            async def scenario():
                vault_a, vault_b = BrokerService(a, session_factory=factory), BrokerService(b, session_factory=factory)
                profile = await vault_a.create_profile(BrokerProfileCreateRequest(label="testnet", adapter="bybit", environment="testnet", credentials={"api_key": "test-api-key", "api_secret": "test-api-secret"}))
                self.assertNotIn("test-api-secret", json.dumps(profile.model_dump()))
                with factory() as db:
                    stored = db.get(BrokerProfile, uuid.UUID(profile.id))
                    self.assertNotIn("test-api-secret", stored.encrypted_credentials)
                    self.assertEqual(decrypt_credentials(stored.encrypted_credentials)["api_secret"], "test-api-secret")
                self.assertEqual((await vault_b.list_profiles())["total"], 0)
                for action in (vault_b.get_profile, vault_b.delete_profile):
                    with self.assertRaises(NotFoundError):
                        await action(uuid.UUID(profile.id))
                dashboard_b = DashboardService(b, session_factory=factory)
                try:
                    with self.assertRaisesRegex(NotFoundError, "Broker profile"):
                        await dashboard_b.deploy_strategy("global", broker_profile_id=uuid.UUID(profile.id), mode="paper")
                finally:
                    await dashboard_b.aclose()
                jobs_a, jobs_b = BacktestService(a, session_factory=factory), BacktestService(b, session_factory=factory)
                payload = BacktestCreateRequest(strategy_id="private", start_date="2026-01-01T00:00:00Z", end_date="2026-01-02T00:00:00Z", config={"period": 20})
                with self.assertRaises(NotFoundError):
                    await jobs_b.create_backtest(payload)
                job = await jobs_a.create_backtest(payload)
                self.assertEqual(job.status, "queued")
                self.assertEqual(job.config, {"period": 20})
                self.assertIsNone(job.result_summary)
                self.assertIsNone(job.error_message)
                self.assertIsNone(job.completed_at)
                with factory() as db:
                    self.assertEqual(db.get(BacktestJob, uuid.UUID(job.id)).status, "queued")
                with self.assertRaises(NotFoundError):
                    await jobs_b.get_backtest(uuid.UUID(job.id))
                self.assertEqual((await jobs_b.list_backtests())["total"], 0)
                page = await jobs_a.list_backtests(limit=1)
                self.assertEqual(page["backtests"][0].id, job.id)
                self.assertEqual(page["items"], page["backtests"])
                await vault_a.delete_profile(uuid.UUID(profile.id))
            asyncio.run(scenario())
        finally:
            engine.dispose()
            with admin.begin() as conn:
                conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            admin.dispose()


if __name__ == "__main__":
    unittest.main()
