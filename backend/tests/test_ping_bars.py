"""Log-only strategies must not acquire order-sizing fields or trading behavior."""

from unittest.mock import AsyncMock, patch

import pytest

from app.catalog.strategies import GLOBAL_STRATEGY_SEEDS
from app.core.errors import BadRequestError
from app.db.models import Strategy
from app.services.conductor_client import ConductorClient
from app.services.strategy_config import validate_strategy_config
from app.services.strategy_discovery import discover_strategy_from_file
from test_api_contracts import account


SEED = next(seed for seed in GLOBAL_STRATEGY_SEEDS if seed["slug"] == "ping_bars")


def test_discovery_and_validation_without_trade_size():
    discovered = discover_strategy_from_file("ping_bars.py")
    assert discovered.class_name == "PingBars"
    assert discovered.config_class == "PingBarsConfig"
    assert discovered.requires_market_data is True
    assert "trade_size" not in discovered.default_config
    validate_strategy_config(
        "ping_bars", SEED["default_config"], requires_market_data=True
    )
    with pytest.raises(BadRequestError):
        validate_strategy_config(
            "ping_bars",
            {**SEED["default_config"], "bar_type": "WRONG-1-MINUTE-LAST-EXTERNAL"},
            requires_market_data=True,
        )


@pytest.mark.asyncio
async def test_log_only_preset_and_dispatch_have_no_order_parameters(api, db_factory):
    client, _ = api
    _, headers = await account(client, "ping-bars-owner")
    with db_factory() as db:
        db.add(Strategy(**SEED, source_path="ping_bars.py"))
        db.commit()
    preset = await client.post(
        "/api/v1/strategy-presets",
        headers=headers,
        json={"strategy_id": "ping_bars", "name": "Bar logger", "config": {}},
    )
    assert preset.status_code == 201, preset.text
    assert set(preset.json()["config"]) == {"instrument_id", "bar_type"}
    broker = await client.post(
        "/api/v1/brokers",
        headers=headers,
        json={
            "label": "Bar data",
            "adapter": "bybit",
            "environment": "testnet",
            "credentials": {"api_key": "fake-key", "api_secret": "fake-secret"},
        },
    )
    assert broker.status_code == 201, broker.text
    with patch.object(
        ConductorClient, "enqueue_and_wait", new_callable=AsyncMock
    ) as dispatch:
        dispatch.return_value = {
            "status": "ok",
            "node_id": "ping-bars-test",
            "data": {"status": "Running"},
        }
        response = await client.post(
            "/api/v1/nodes",
            headers=headers,
            json={
                "strategy_id": "ping_bars",
                "mode": "paper",
                "broker_profile_id": broker.json()["id"],
                "config": preset.json()["config"],
            },
        )
        assert response.status_code == 201, response.text
        config = dispatch.call_args.args[0]["payload"]["strategy"]["config"]
        assert set(config) == {"instrument_id", "bar_type"}
        assert "fake-secret" not in response.text
