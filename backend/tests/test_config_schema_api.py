"""Real registration, presets, deployments and backtests share source-based validation."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.db.models import Strategy, StrategyPreset, TradingNode
from app.services.conductor_client import ConductorClient
from app.services.refresh_strategy_schemas import refresh_schemas
from test_api_contracts import account

INSTRUMENT = "ETHUSDT-LINEAR.BYBIT"
BAR = INSTRUMENT + "-1-MINUTE-LAST-EXTERNAL"


@pytest.mark.asyncio
@pytest.mark.parametrize("trading", [False, True])
async def test_custom_source_fields_used_by_all_write_apis(
    api, db_factory, tmp_path, trading
):
    client, _ = api
    _, headers = await account(client, "schema-user")
    slug = "bespoke_execution" if trading else "bespoke_observer"
    instrument_field = "instrument_id" if trading else "asset"
    fields = "    quantity: Annotated[Decimal, Meta(gt=0)]\n" if trading else ""
    source = (
        """
raise RuntimeError("Never execute this artifact during registration")
class BespokeConfig(StrategyConfig):
    instrument_id: InstrumentId
    bar_type: BarType
    counter: int = 0
    enabled: bool = False
    label: str = ""
"""
        + fields
        + """
class Bespoke(Strategy):
    pass
"""
    )
    root = tmp_path / "strategies"
    root.mkdir()
    source = source.replace(
        "instrument_id: InstrumentId", instrument_field + ": InstrumentId"
    )
    (root / (slug + ".py")).write_text(source)
    with patch("shared.artifacts.store.REPO_ROOT", tmp_path):
        response = await client.post(
            "/api/v1/strategies", json={"filename": slug + ".py"}, headers=headers
        )
    assert response.status_code == 201, response.text
    schema = response.json()["config_schema"]
    assert ("quantity" in schema["required"]) is trading
    assert "trade_size" not in schema["properties"]
    assert response.json()["default_config"] == {
        "counter": 0,
        "enabled": False,
        "label": "",
    }
    listed = (await client.get("/api/v1/strategies", headers=headers)).json()[
        "strategies"
    ]
    assert listed[0]["config_schema"] == schema
    broker = (
        await client.post(
            "/api/v1/brokers",
            headers=headers,
            json={
                "label": "Schema test",
                "adapter": "bybit",
                "environment": "testnet",
                "credentials": {"api_key": "fake", "api_secret": "fake"},
            },
        )
    ).json()
    config = {
        instrument_field: INSTRUMENT,
        "bar_type": BAR,
        **({"quantity": "1.25"} if trading else {}),
    }
    backtest = {
        "strategy_id": slug,
        "start_date": "2026-12-01T00:00:00Z",
        "end_date": "2026-12-02T00:00:00Z",
        "symbol": "ETHUSDT",
        "timeframe": "1m",
    }
    with patch.object(
        ConductorClient, "enqueue_and_wait", new_callable=AsyncMock
    ) as dispatch:
        # Required custom fields and their types are validated before dispatch.
        for invalid in [
            {**config, "counter": "0"},
            {**config, "enabled": 0},
            {**config, "trade_size": "0.001"},
            {
                k: v
                for k, v in config.items()
                if k != ("quantity" if trading else "bar_type")
            },
            *([{**config, "quantity": "0"}] if trading else []),
        ]:
            for endpoint, payload in [
                (
                    "strategy-presets",
                    {"strategy_id": slug, "name": "Invalid", "config": invalid},
                ),
                (
                    "nodes",
                    {
                        "strategy_id": slug,
                        "mode": "paper",
                        "broker_profile_id": broker["id"],
                        "config": invalid,
                    },
                ),
                ("backtests", {**backtest, "config": invalid}),
            ]:
                result = await client.post(
                    "/api/v1/" + endpoint, headers=headers, json=payload
                )
                assert result.status_code == 400, (endpoint, result.text)
        dispatch.assert_not_awaited()
        preset = await client.post(
            "/api/v1/strategy-presets",
            headers=headers,
            json={"strategy_id": slug, "name": "Valid", "config": config},
        )
        assert preset.status_code == 201, preset.text
        merged = {**config, "counter": 0, "enabled": False, "label": ""}
        assert preset.json()["config"] == merged
        historical = await client.post(
            "/api/v1/backtests", headers=headers, json={**backtest, "config": config}
        )
        assert historical.status_code == 201, historical.text
        assert historical.json()["config"] == merged
        dispatch.return_value = {
            "status": "ok",
            "node_id": "schema-worker",
            "data": {"status": "Running"},
        }
        deployed = await client.post(
            "/api/v1/nodes",
            headers=headers,
            json={
                "strategy_id": slug,
                "mode": "paper",
                "broker_profile_id": broker["id"],
                "config": config,
            },
        )
        assert deployed.status_code == 201, deployed.text
        assert dispatch.call_args.args[0]["payload"]["strategy"]["config"] == merged
    # Editing presets never changes the already-persisted launch snapshot.
    changed = await client.put(
        "/api/v1/strategy-presets/" + preset.json()["id"],
        headers=headers,
        json={
            "strategy_id": slug,
            "name": "Edited",
            "config": {**config, "counter": 7},
        },
    )
    assert changed.status_code == 200
    with db_factory() as db:
        node = db.scalar(
            select(TradingNode).where(TradingNode.node_id == "schema-worker")
        )
        assert node.strategy_config == merged


@pytest.mark.asyncio
async def test_legacy_unavailable_schema_and_explicit_refresh(
    api, db_factory, tmp_path
):
    client, _ = api
    owner, headers = await account(client, "legacy-user")
    root = tmp_path / "strategies"
    root.mkdir()
    (root / "legacy.py").write_text("""
raise RuntimeError("Must not be imported")
class LegacyConfig(StrategyConfig):
    note: str = "code default"
class Legacy(Strategy):
    pass
""")
    with db_factory() as db:
        strategy = Strategy(
            slug="legacy",
            name="Legacy",
            module="strategies.legacy",
            class_name="Legacy",
            config_class="LegacyConfig",
            source_url="local://strategies",
            source_path="legacy.py",
            created_by_user_id=uuid.UUID(owner["id"]),
            default_config={"note": "application default", "obsolete": 1},
            requires_market_data=False,
        )
        db.add(strategy)
        db.flush()
        preset = StrategyPreset(
            user_id=uuid.UUID(owner["id"]),
            strategy_id=strategy.id,
            name="Existing",
            config={"note": "saved snapshot"},
        )
        db.add(preset)
        db.commit()
        preset_id = preset.id
    payload = {"strategy_id": "legacy", "name": "New", "config": {}}
    error = await client.post("/api/v1/strategy-presets", headers=headers, json=payload)
    assert error.status_code == 400
    assert error.json()["code"] == "config_schema_unavailable"
    with patch("shared.artifacts.store.REPO_ROOT", tmp_path):
        assert refresh_schemas(db_factory, slug="legacy") == [
            {"slug": "legacy", "status": "refreshed"}
        ]
    response = await client.post(
        "/api/v1/strategy-presets", headers=headers, json=payload
    )
    assert response.status_code == 201, response.text
    assert response.json()["config"] == {"note": "application default"}
    with db_factory() as db:
        assert db.get(StrategyPreset, preset_id).config == {"note": "saved snapshot"}


@pytest.mark.asyncio
async def test_nullable_and_multiple_typed_instruments_preserve_venue_guards(
    api, tmp_path
):
    client, _ = api
    _, headers = await account(client, "bundle-user")
    root = tmp_path / "strategies"
    root.mkdir()
    (root / "bundle.py").write_text("""
class BundleConfig(StrategyConfig):
    assets: list[InstrumentId] | None = None
    bars: BarType | None = None
class Bundle(Strategy):
    pass
""")
    with patch("shared.artifacts.store.REPO_ROOT", tmp_path):
        registered = await client.post(
            "/api/v1/strategies", headers=headers, json={"filename": "bundle.py"}
        )
    assert registered.status_code == 201, registered.text
    assert registered.json()["requires_market_data"] is True
    broker_payload = {
        "label": "All instruments",
        "adapter": "bybit",
        "environment": "testnet",
        "credentials": {"api_key": "fake", "api_secret": "fake"},
    }
    broker = (
        await client.post("/api/v1/brokers", headers=headers, json=broker_payload)
    ).json()
    restricted = (
        await client.post(
            "/api/v1/brokers",
            headers=headers,
            json={
                **broker_payload,
                "label": "Restricted",
                "metadata": {"instrument_ids": [INSTRUMENT]},
            },
        )
    ).json()
    with patch.object(
        ConductorClient, "enqueue_and_wait", new_callable=AsyncMock
    ) as dispatch:
        base = {
            "strategy_id": "bundle",
            "mode": "paper",
            "broker_profile_id": broker["id"],
        }
        wrong = await client.post(
            "/api/v1/nodes",
            headers=headers,
            json={**base, "config": {"assets": [INSTRUMENT, "BTCUSDT-PERP.BINANCE"]}},
        )
        assert wrong.status_code == 400, wrong.text
        denied = await client.post(
            "/api/v1/nodes",
            headers=headers,
            json={
                **base,
                "broker_profile_id": restricted["id"],
                "config": {"assets": [INSTRUMENT, "BTCUSDT-LINEAR.BYBIT"]},
            },
        )
        assert denied.status_code == 400, denied.text
        dispatch.assert_not_awaited()
        dispatch.return_value = {
            "status": "ok",
            "node_id": "nullable-worker",
            "data": {"status": "Running"},
        }
        nullable = await client.post(
            "/api/v1/nodes", headers=headers, json={**base, "config": {}}
        )
        assert nullable.status_code == 201, nullable.text
        assert dispatch.call_args.args[0]["payload"]["strategy"]["config"] == {
            "assets": None,
            "bars": None,
        }
        dispatch.return_value = {
            "status": "ok",
            "node_id": "bundle-worker",
            "data": {"status": "Running"},
        }
        actual = {"assets": [INSTRUMENT, "BTCUSDT-LINEAR.BYBIT"], "bars": BAR}
        loaded = await client.post(
            "/api/v1/nodes", headers=headers, json={**base, "config": actual}
        )
        assert loaded.status_code == 201, loaded.text
        payload = dispatch.call_args.args[0]["payload"]
        assert payload["broker"]["config"]["instrument_ids"] == actual["assets"]
        assert payload["strategy"]["config"] == actual
