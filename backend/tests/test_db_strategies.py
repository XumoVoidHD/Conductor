"""Tests for db://strategies lifecycle, tenant isolation, validation, and sandbox enforcement."""
from __future__ import annotations

import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from app.db.models import BacktestJob, DB_STRATEGY_SOURCE_URL, Strategy, User, UserRole
from app.services import backtest_worker as worker
from app.services.conductor_client import ConductorClient
from app.services.strategy_draft_service import DEFAULT_STARTER_STRATEGY
from app.services.strategy_validator import MAX_SOURCE_BYTES, validate_strategy_source
from conductor_node.deploy import _materialize_strategy_artifact, build_bootstrap_dict
from conductor_node.schemas import ConductorCommand, parse_deploy_payload
from test_api_contracts import account

REPO_ROOT = Path(__file__).resolve().parents[2]

VALID_STRATEGY = '''"""Minimal valid DB strategy."""
from __future__ import annotations

from decimal import Decimal
from nautilus_trader.config import PositiveInt, StrategyConfig
from nautilus_trader.trading.strategy import Strategy


class SampleDbConfig(StrategyConfig, frozen=True):
    instrument_id: str = "BTCUSDT-LINEAR.BYBIT"
    bar_type: str = "BTCUSDT-LINEAR.BYBIT-1-HOUR-LAST-EXTERNAL"
    trade_size: Decimal = Decimal("0.01")
    period: PositiveInt = 10


class SampleDbStrategy(Strategy):
    def __init__(self, config: SampleDbConfig) -> None:
        super().__init__(config)
'''


def _wrap_strategy(body_lines: str, *, imports: str = "") -> str:
    return (
        f"from __future__ import annotations\n{imports}\n"
        "from nautilus_trader.config import StrategyConfig\n"
        "from nautilus_trader.trading.strategy import Strategy\n\n"
        "class BadConfig(StrategyConfig, frozen=True):\n    pass\n\n"
        "class BadStrategy(Strategy):\n"
        "    def on_start(self) -> None:\n"
        f"{body_lines}\n"
    )


@pytest.mark.asyncio
async def test_db_strategy_lifecycle_snapshot_and_deploy_materialization(api, db_factory, tmp_path):
    client, _ = api
    admin, admin_headers = await account(client, "strat-admin")
    with db_factory() as db:
        db.get(User, uuid.UUID(admin["id"])).role = UserRole.ADMIN
        db.commit()

    # Register copies of all real trading strategies into Postgres.
    for slug in (
        "ema_cross",
        "rsi_cross",
        "hello_bars",
        "ping_bars",
        "macd_cross",
        "bollinger_reversion",
        "donchian_breakout",
    ):
        source = (REPO_ROOT / "strategies" / f"{slug}.py").read_text(encoding="utf-8")
        resp = await client.post(
            "/api/v1/strategies",
            json={"slug": f"db_{slug}", "source_code": source, "is_public": True},
            headers=admin_headers,
        )
        assert resp.status_code == 201, (slug, resp.text)
        body = resp.json()
        assert body["source_url"] == DB_STRATEGY_SOURCE_URL
        assert body["version"] == 1
        assert body["config_schema"] is not None

    # Update db_ping_bars -> version increments to 2.
    updated_src = VALID_STRATEGY.replace("period: PositiveInt = 10", "period: PositiveInt = 25")
    reg = await client.post(
        "/api/v1/strategies",
        json={"slug": "sample_db", "source_code": VALID_STRATEGY, "is_public": True},
        headers=admin_headers,
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["version"] == 1

    # Queue backtest on v1, then update strategy to v2; claim_job must snapshot v1 source.
    bt = await client.post(
        "/api/v1/backtests",
        json={
            "strategy_id": "sample_db",
            "symbol": "BTCUSDT-LINEAR.BYBIT",
            "timeframe": "1h",
            "start_date": "2026-11-01T00:00:00Z",
            "end_date": "2026-11-02T00:00:00Z",
            "initial_balance": 10000,
        },
        headers=admin_headers,
    )
    assert bt.status_code == 201, bt.text

    put = await client.put(
        "/api/v1/strategies/sample_db",
        json={"source_code": updated_src, "allow_source_view": True},
        headers=admin_headers,
    )
    assert put.status_code == 200, put.text
    assert put.json()["version"] == 2
    assert put.json()["default_config"]["period"] == 25

    with patch.object(worker, "SessionLocal", db_factory):
        claimed = worker.claim_job()
    assert claimed is not None
    _job_id, job_payload = claimed
    assert "period: PositiveInt = 10" in job_payload["strategy"]["source_code"]
    assert "period: PositiveInt = 25" not in job_payload["strategy"]["source_code"]

    # Deploy DB strategy -> Redis payload contains source_code; materialization omits it from bootstrap.json.
    with patch.object(ConductorClient, "enqueue_and_wait", new_callable=AsyncMock) as dispatch:
        dispatch.return_value = {
            "status": "ok",
            "node_id": "tn-db01",
            "data": {
                "node_id": "tn-db01",
                "status": "Stopped",
                "control_host": "127.0.0.1",
                "control_port": 9010,
                "alive": True,
                "ready": True,
            },
        }
        dep = await client.post(
            "/api/v1/nodes",
            json={"strategy_id": "sample_db", "mode": "paper"},
            headers=admin_headers,
        )
        assert dep.status_code == 201, dep.text
        enqueued_cmd = dispatch.call_args.args[0]

    parsed = parse_deploy_payload(ConductorCommand.from_dict(enqueued_cmd))
    assert parsed.strategy is not None
    assert "period: PositiveInt = 25" in (parsed.strategy.source_code or "")
    with patch("conductor_node.deploy.NODES_DIR", tmp_path), patch("conductor_node.deploy.runtime_is_docker", return_value=False):
        _materialize_strategy_artifact(parsed, "tn-db01")
    bootstrap = build_bootstrap_dict(parsed, node_id="tn-db01", control_port=9010, control_host="127.0.0.1")
    assert "source_code" not in bootstrap["strategy"]
    assert (tmp_path / "tn-db01" / "artifacts" / "strategies" / "sample_db.py").is_file()


@pytest.mark.asyncio
async def test_public_private_visibility_slug_namespacing_and_drafts(api, db_factory):
    client, _ = api
    admin, admin_headers = await account(client, "pub-admin")
    _, alice_headers = await account(client, "alice-priv")
    _, bob_headers = await account(client, "bob-priv")
    with db_factory() as db:
        db.get(User, uuid.UUID(admin["id"])).role = UserRole.ADMIN
        db.commit()

    # Non-admin cannot register public strategy.
    denied_pub = await client.post(
        "/api/v1/strategies",
        json={"slug": "user_pub", "source_code": VALID_STRATEGY, "is_public": True},
        headers=alice_headers,
    )
    assert denied_pub.status_code == 403

    # Admin creates hidden-source public and viewable-source public strategies.
    hidden = await client.post(
        "/api/v1/strategies",
        json={"slug": "admin_hidden", "source_code": VALID_STRATEGY, "is_public": True, "allow_source_view": False},
        headers=admin_headers,
    )
    open_pub = await client.post(
        "/api/v1/strategies",
        json={"slug": "admin_open", "source_code": VALID_STRATEGY, "is_public": True, "allow_source_view": True},
        headers=admin_headers,
    )
    assert hidden.status_code == 201 and open_pub.status_code == 201

    assert (await client.get("/api/v1/strategies/admin_hidden/source", headers=alice_headers)).status_code == 403
    assert (await client.get("/api/v1/strategies/admin_open/source", headers=alice_headers)).status_code == 200
    assert (await client.put("/api/v1/strategies/admin_open", json={"source_code": VALID_STRATEGY}, headers=alice_headers)).status_code == 403

    # Regular user can backtest public strategy even when source is hidden.
    pub_bt = await client.post(
        "/api/v1/backtests",
        json={
            "strategy_id": "admin_hidden",
            "symbol": "BTCUSDT-LINEAR.BYBIT",
            "timeframe": "1h",
            "start_date": "2026-11-01T00:00:00Z",
            "end_date": "2026-11-02T00:00:00Z",
        },
        headers=alice_headers,
    )
    assert pub_bt.status_code == 201

    # Alice and Bob both register private "ema_scalper" without slug collision and stay isolated.
    a_reg = await client.post("/api/v1/strategies", json={"slug": "ema_scalper", "source_code": VALID_STRATEGY}, headers=alice_headers)
    b_reg = await client.post("/api/v1/strategies", json={"slug": "ema_scalper", "source_code": VALID_STRATEGY}, headers=bob_headers)
    assert a_reg.status_code == 201 and b_reg.status_code == 201
    a_slug, b_slug = a_reg.json()["slug"], b_reg.json()["slug"]
    assert a_slug != b_slug and a_slug.startswith("u_") and b_slug.startswith("u_")

    assert (await client.get(f"/api/v1/strategies/{a_slug}/source", headers=bob_headers)).status_code == 404
    assert (await client.put(f"/api/v1/strategies/{a_slug}", json={"source_code": VALID_STRATEGY}, headers=bob_headers)).status_code == 404
    assert (await client.post("/api/v1/backtests", json={"strategy_id": a_slug, "symbol": "BTCUSDT-LINEAR.BYBIT", "timeframe": "1h", "start_date": "2026-11-01T00:00:00Z", "end_date": "2026-11-02T00:00:00Z"}, headers=bob_headers)).status_code == 404
    assert (await client.post("/api/v1/nodes", json={"strategy_id": a_slug, "mode": "paper"}, headers=bob_headers)).status_code == 404

    # Drafts: create, stub chat message, update, publish -> update existing, and isolate across users.
    draft = await client.post("/api/v1/strategy-drafts", json={"name": "Alice Draft", "slug": "draft_bot"}, headers=alice_headers)
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()["id"]
    assert draft.json()["validation"]["valid"] is True
    assert DEFAULT_STARTER_STRATEGY in draft.json()["source_code"]

    msg = await client.post(f"/api/v1/strategy-drafts/{draft_id}/messages", json={"content": "Add RSI filter"}, headers=alice_headers)
    assert msg.status_code == 200
    assert [m["role"] for m in msg.json()["messages"]] == ["user", "assistant"]

    pub1 = await client.post(f"/api/v1/strategy-drafts/{draft_id}/publish", json={"slug": "draft_bot"}, headers=alice_headers)
    assert pub1.status_code == 200 and pub1.json()["version"] == 1
    pub2 = await client.post(f"/api/v1/strategy-drafts/{draft_id}/publish", json={}, headers=alice_headers)
    assert pub2.status_code == 200 and pub2.json()["version"] == 2 and pub2.json()["slug"] == pub1.json()["slug"]

    for method, url, payload in (
        ("get", f"/api/v1/strategy-drafts/{draft_id}", None),
        ("put", f"/api/v1/strategy-drafts/{draft_id}", {"name": "Hijack"}),
        ("post", f"/api/v1/strategy-drafts/{draft_id}/messages", {"content": "Hi"}),
        ("post", f"/api/v1/strategy-drafts/{draft_id}/publish", {}),
        ("delete", f"/api/v1/strategy-drafts/{draft_id}", None),
    ):
        r = await getattr(client, method)(url, **({"json": payload} if payload is not None else {}), headers=bob_headers)
        assert r.status_code == 404


BAD_SOURCES = [
    ("import_os", _wrap_strategy("        os.system('id')", imports="import os")),
    ("import_subprocess", _wrap_strategy("        subprocess.run(['id'])", imports="import subprocess")),
    ("import_socket", _wrap_strategy("        socket.socket()", imports="import socket")),
    ("import_urllib", _wrap_strategy("        urllib.request.urlopen('http://x')", imports="import urllib.request")),
    ("import_sys", _wrap_strategy("        _ = sys.modules", imports="import sys")),
    ("import_threading", _wrap_strategy("        threading.Thread()", imports="import threading")),
    ("import_pathlib", _wrap_strategy("        Path('/etc/passwd')", imports="from pathlib import Path")),
    ("relative_import", _wrap_strategy("        pass", imports="from . import helper")),
    ("bundled_running_ping", (REPO_ROOT / "strategies" / "running_ping.py").read_text(encoding="utf-8")),
    ("open_builtin", _wrap_strategy("        open('/etc/passwd').read()")),
    ("eval_builtin", _wrap_strategy("        eval('1+1')")),
    ("exec_builtin", _wrap_strategy("        exec('x=1')")),
    ("dunder_import", _wrap_strategy("        __import__('os')")),
    ("compile_builtin", _wrap_strategy("        compile('1', 'x', 'eval')")),
    ("globals_builtin", _wrap_strategy("        globals()")),
    ("locals_builtin", _wrap_strategy("        locals()")),
    ("setattr_builtin", _wrap_strategy("        setattr(self, 'x', 1)")),
    ("dunder_subclasses", _wrap_strategy("        _ = ().__class__.__bases__[0].__subclasses__()")),
    ("dunder_globals", _wrap_strategy("        _ = self.on_start.__globals__")),
    ("getattr_dunder", _wrap_strategy("        _ = getattr(self, '__class__')")),
    ("getattr_dynamic", _wrap_strategy("        k = 'foo'\n        _ = getattr(self, k)")),
    ("pandas_read_csv", _wrap_strategy("        pd.read_csv('/etc/passwd')", imports="import pandas as pd")),
    ("pandas_read_pickle", _wrap_strategy("        pd.read_pickle('x.pkl')", imports="import pandas as pd")),
    ("pandas_to_csv", _wrap_strategy("        df.to_csv('/tmp/x.csv')")),
    ("numpy_load", _wrap_strategy("        np.load('x.npy')", imports="import numpy as np")),
    ("pandas_alias", _wrap_strategy("        fn = pd.read_csv\n        fn('/etc/passwd')", imports="import pandas as pd")),
    ("syntax_error", "class Broken(Strategy):\n    def on_start(:\n        pass\n"),
    ("null_byte", VALID_STRATEGY + "\n# \x00"),
    ("oversized", VALID_STRATEGY + "\n# " + ("x" * MAX_SOURCE_BYTES)),
    ("no_strategy", "from nautilus_trader.config import StrategyConfig\nclass C(StrategyConfig): pass\n"),
    ("two_leaf_strategies", "from nautilus_trader.config import StrategyConfig\nfrom nautilus_trader.trading.strategy import Strategy\nclass C(StrategyConfig): pass\nclass S1(Strategy): pass\nclass S2(Strategy): pass\n"),
    ("missing_config_inheritance", "from nautilus_trader.trading.strategy import Strategy\nclass NotCfg:\n    pass\nclass S(Strategy):\n    def __init__(self, config: NotCfg): pass\n"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("case_id,bad_source", BAD_SOURCES, ids=[c[0] for c in BAD_SOURCES])
async def test_adversarial_bad_strategies_rejected(api, case_id, bad_source):
    client, _ = api
    _, headers = await account(client, f"adv_{case_id[:16]}")

    val = await client.post("/api/v1/strategies/validate", json={"source_code": bad_source}, headers=headers)
    assert val.status_code == 200
    assert val.json()["valid"] is False, (case_id, val.json())
    assert len(val.json()["errors"]) >= 1

    reg = await client.post("/api/v1/strategies", json={"slug": "bad_strat", "source_code": bad_source}, headers=headers)
    assert reg.status_code == 400, (case_id, reg.text)


@pytest.mark.asyncio
async def test_defense_in_depth_rejects_corrupted_db_source_at_backtest_and_deploy(api, db_factory, tmp_path):
    client, _ = api
    user, headers = await account(client, "defense-user")
    bad_src = _wrap_strategy("        import os\n        os.system('whoami')")
    with db_factory() as db:
        db.add(
            Strategy(
                slug="corrupt_db",
                name="Corrupt",
                module="strategies.corrupt_db",
                class_name="BadStrategy",
                config_class="BadConfig",
                default_config={},
                config_schema={"version": 1, "type": "object", "properties": {}, "required": []},
                requires_market_data=False,
                is_global=False,
                created_by_user_id=uuid.UUID(user["id"]),
                source_url=DB_STRATEGY_SOURCE_URL,
                source_path="corrupt_db.py",
                source_code=bad_src,
            )
        )
        db.commit()

    with patch.object(ConductorClient, "enqueue_and_wait", new_callable=AsyncMock) as dispatch:
        dep = await client.post("/api/v1/nodes", json={"strategy_id": "corrupt_db", "mode": "paper"}, headers=headers)
        assert dep.status_code == 400
        dispatch.assert_not_awaited()

    bt = await client.post(
        "/api/v1/backtests",
        json={
            "strategy_id": "corrupt_db",
            "symbol": "BTCUSDT-LINEAR.BYBIT",
            "timeframe": "1h",
            "start_date": "2026-11-01T00:00:00Z",
            "end_date": "2026-11-02T00:00:00Z",
        },
        headers=headers,
    )
    assert bt.status_code == 400

    docker_client = Mock()
    res = worker.execute_job(
        docker_client,
        "defense-job",
        {
            "strategy": {
                "slug": "corrupt_db",
                "module": "strategies.corrupt_db",
                "source_url": DB_STRATEGY_SOURCE_URL,
                "source_code": bad_src,
            }
        },
        "/catalog",
        output_dir=str(tmp_path),
        output_volume=str(tmp_path),
    )
    assert res["status"] == "failed"
    assert "validation failed" in res["error_message"].lower()
    docker_client.containers.run.assert_not_called()


def _docker_and_catalog_available() -> bool:
    if not (REPO_ROOT / "data" / "catalog").is_dir():
        return False
    try:
        import docker

        c = docker.from_env()
        c.images.get(os.getenv("TRADING_NODE_IMAGE", "conductor-trading-node:latest"))
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _docker_and_catalog_available(), reason="Requires Docker trading-node image and data/catalog")
def test_real_docker_runtime_crash_and_timeout_cleanup(monkeypatch):
    import docker

    docker_client = docker.from_env()
    catalog = str((REPO_ROOT / "data" / "catalog").resolve())

    crash_src = _wrap_strategy("        raise RuntimeError('intentional crash')")
    loop_src = _wrap_strategy("        while True:\n            pass")

    assert validate_strategy_source(crash_src, "u_crash").valid
    assert validate_strategy_source(loop_src, "u_loop").valid

    with tempfile.TemporaryDirectory() as tmp:
        crash_res = worker.execute_job(
            docker_client,
            f"crash-{uuid.uuid4().hex[:8]}",
            {
                "symbol": "BTCUSDT-LINEAR.BYBIT",
                "timeframe": "1h",
                "start_date": "2026-11-01T00:00:00Z",
                "end_date": "2026-11-02T00:00:00Z",
                "initial_balance": 10000.0,
                "config": {},
                "strategy": {
                    "slug": "u_crash",
                    "module": "strategies.u_crash",
                    "class_name": "BadStrategy",
                    "config_class": "BadConfig",
                    "source_url": DB_STRATEGY_SOURCE_URL,
                    "source_code": crash_src,
                },
            },
            catalog,
            output_dir=tmp,
            output_volume=tmp,
        )
        assert crash_res["status"] == "failed"
        assert list(Path(tmp).iterdir()) == []

        monkeypatch.setenv("BACKTEST_TIMEOUT_SECONDS", "3")
        loop_job_id = f"loop-{uuid.uuid4().hex[:8]}"
        loop_res = worker.execute_job(
            docker_client,
            loop_job_id,
            {
                "symbol": "BTCUSDT-LINEAR.BYBIT",
                "timeframe": "1h",
                "start_date": "2026-11-01T00:00:00Z",
                "end_date": "2026-11-02T00:00:00Z",
                "initial_balance": 10000.0,
                "config": {},
                "strategy": {
                    "slug": "u_loop",
                    "module": "strategies.u_loop",
                    "class_name": "BadStrategy",
                    "config_class": "BadConfig",
                    "source_url": DB_STRATEGY_SOURCE_URL,
                    "source_code": loop_src,
                },
            },
            catalog,
            output_dir=tmp,
            output_volume=tmp,
        )
        assert loop_res["status"] == "failed"
        assert list(Path(tmp).iterdir()) == []
        assert docker_client.containers.list(all=True, filters={"label": f"conductor.backtest_id={loop_job_id}"}) == []
