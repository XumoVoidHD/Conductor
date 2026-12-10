"""Persistent settings, tenant isolation, and launch configuration validation."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.catalog.strategies import GLOBAL_STRATEGY_SEEDS
from app.core.errors import BadRequestError
from app.db.models import Strategy, StrategyPreset, TradingNode
from app.services.conductor_client import ConductorClient
from app.services.strategy_config import validate_strategy_config
from test_api_contracts import account


@pytest.mark.asyncio
async def test_presets_crud_access_validation_and_snapshot(api, db_factory):
    client, _ = api
    owner, headers = await account(client, "settings-owner")
    _, other = await account(client, "settings-other")
    with db_factory() as db:
        for seed in GLOBAL_STRATEGY_SEEDS:
            db.add(
                Strategy(
                    **{k: v for k, v in seed.items() if k != "is_global"},
                    is_global=True,
                    source_path=seed["slug"] + ".py",
                )
            )
        db.commit()
    payload = dict(
        strategy_id="ema_cross", name="BTC paper", config={"fast_ema_period": 5}
    )
    response = await client.post(
        "/api/v1/strategy-presets", json=payload, headers=headers
    )
    assert response.status_code == 201, response.text
    preset = response.json()
    assert preset["config"]["slow_ema_period"] == 20
    assert preset["config"]["fast_ema_period"] == 5
    assert (
        await client.post("/api/v1/strategy-presets", json=payload, headers=headers)
    ).status_code == 409
    assert (await client.get("/api/v1/strategy-presets", headers=other)).json()[
        "items"
    ] == []
    path = "/api/v1/strategy-presets/" + preset["id"]
    assert (await client.put(path, json=payload, headers=other)).status_code == 404
    assert (await client.delete(path, headers=other)).status_code == 404
    invalid = {**payload, "config": {"fast_ema_period": 30}}
    assert (await client.put(path, json=invalid, headers=headers)).status_code == 400
    assert (
        await client.post(
            "/api/v1/strategy-presets", json={**payload, "name": "   "}, headers=headers
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/strategy-presets",
            json={**payload, "strategy_id": "missing"},
            headers=headers,
        )
    ).status_code == 404
    updated = await client.put(
        path,
        json={**payload, "name": "Updated", "config": {"fast_ema_period": 6}},
        headers=headers,
    )
    assert updated.json()["config"]["fast_ema_period"] == 6
    broker = (
        await client.post(
            "/api/v1/brokers",
            headers=headers,
            json=dict(
                label="sandbox",
                adapter="bybit",
                environment="testnet",
                credentials={"api_key": "fake-key", "api_secret": "fake-secret"},
            ),
        )
    ).json()
    with patch.object(
        ConductorClient, "enqueue_and_wait", new_callable=AsyncMock
    ) as dispatch:
        dispatch.return_value = {
            "status": "ok",
            "node_id": "preset-node",
            "data": {"status": "Running"},
        }
        launched = await client.post(
            "/api/v1/nodes",
            headers=headers,
            json=dict(
                strategy_id="ema_cross",
                mode="paper",
                broker_profile_id=broker["id"],
                config={
                    **updated.json()["config"],
                    "instrument_id": "ETHUSDT-LINEAR.BYBIT",
                    "bar_type": "ETHUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL",
                },
            ),
        )
        assert launched.status_code == 201, launched.text
        assert dispatch.await_count == 1
        assert dispatch.call_args.args[0]["payload"]["broker"]["config"][
            "instrument_ids"
        ] == ["ETHUSDT-LINEAR.BYBIT"]
        assert "fake-secret" not in launched.text
    await client.delete(path, headers=headers)
    with db_factory() as db:
        node = db.scalar(
            select(TradingNode).where(TradingNode.node_id == "preset-node")
        )
        assert node.strategy_config["fast_ema_period"] == 6
        assert db.get(StrategyPreset, uuid.UUID(preset["id"])) is None


@pytest.mark.asyncio
async def test_broker_replace_owned_encrypted_and_guards(api, db_factory):
    client, _ = api
    _, a = await account(client, "broker-owner")
    _, b = await account(client, "broker-other")
    payload = dict(
        label="sandbox",
        adapter="binance",
        environment="demo",
        credentials={"api_key": "fake-key-12345", "api_secret": "fake-secret-12345"},
        metadata={"account_type": "usdt_futures"},
    )
    created = await client.post("/api/v1/brokers", json=payload, headers=a)
    assert created.status_code == 201, created.text
    path = "/api/v1/brokers/" + created.json()["id"]
    assert (await client.put(path, json=payload, headers=b)).status_code == 404
    payload["credentials"]["api_secret"] = "replacement-secret-56789"
    updated = await client.put(path, json=payload, headers=a)
    assert updated.status_code == 200
    assert "replacement-secret" not in updated.text
    assert "fake-key" not in updated.text
    from app.core.crypto import decrypt_credentials
    from app.db.models import BrokerProfile

    with db_factory() as db:
        row = db.get(BrokerProfile, uuid.UUID(created.json()["id"]))
        assert "replacement-secret" not in row.encrypted_credentials
        assert (
            decrypt_credentials(row.encrypted_credentials)["api_secret"]
            == "replacement-secret-56789"
        )
    bad = {**payload, "environment": "invalid"}
    assert (await client.put(path, json=bad, headers=a)).status_code == 422
    assert (await client.delete(path, headers=b)).status_code == 404
    assert (await client.delete(path, headers=a)).status_code == 200


@pytest.mark.parametrize(
    "slug,patch_config",
    [
        ("ema_cross", {"trade_size": "NaN"}),
        ("rsi_cross", {"fast_rsi_period": 20}),
        ("hello_bars", {"sell_after_bars": 1}),
        ("ema_cross", {"fast_ema_period": True}),
        ("hello_bars", {"bar_type": "WRONG-1-MINUTE-LAST-EXTERNAL"}),
        ("macd_cross", {"fast_period": 50, "slow_period": 20}),
        ("bollinger_reversion", {"trade_size": "-1"}),
        ("donchian_breakout", {"entry_period": 10, "exit_period": 20}),
    ],
)
def test_invalid_builtin_inputs(slug, patch_config):
    config = next(
        s["default_config"] for s in GLOBAL_STRATEGY_SEEDS if s["slug"] == slug
    )
    with pytest.raises(BadRequestError):
        validate_strategy_config(
            slug, {**config, **patch_config}, requires_market_data=True
        )


def test_ping_has_no_market_fields():
    validate_strategy_config("running_ping", {}, requires_market_data=False)


def test_structured_config_types_are_preserved():
    defaults = {"rules": {"limit": 2}, "symbols": ["BTC"]}
    validate_strategy_config(
        "custom", defaults, requires_market_data=False, defaults=defaults
    )
    with pytest.raises(BadRequestError):
        validate_strategy_config(
            "custom",
            {"rules": '{"limit":3}', "symbols": ["BTC"]},
            requires_market_data=False,
            defaults=defaults,
        )


@pytest.mark.asyncio
async def test_structured_presets_validate_types_through_api(api, db_factory):
    client, _ = api
    owner, headers = await account(client, "structured-owner")
    with db_factory() as db:
        db.add(
            Strategy(
                slug="structured",
                name="Structured",
                module="fixture",
                class_name="Fixture",
                config_class="FixtureConfig",
                default_config={"rules": {"limit": 2}, "symbols": ["BTC"]},
                config_schema={"version": 1, "type": "object", "properties": {"rules": {"type": "object"}, "symbols": {"type": "array", "items": {"type": "string"}}}, "required": []},
                requires_market_data=False,
                source_path="fixture.py",
                created_by_user_id=uuid.UUID(owner["id"]),
                is_global=False,
            )
        )
        db.commit()
    payload = {
        "strategy_id": "structured",
        "name": "Nested",
        "config": {"rules": '{"limit":3}'},
    }
    assert (
        await client.post("/api/v1/strategy-presets", headers=headers, json=payload)
    ).status_code == 400
    payload["config"] = {"rules": {"limit": 3}}
    response = await client.post(
        "/api/v1/strategy-presets", headers=headers, json=payload
    )
    assert response.status_code == 201, response.text
    assert response.json()["config"] == {"rules": {"limit": 3}, "symbols": ["BTC"]}
    page = await client.get(
        "/api/v1/strategy-presets?limit=1&offset=1", headers=headers
    )
    assert page.json() == {"items": [], "has_more": False}
