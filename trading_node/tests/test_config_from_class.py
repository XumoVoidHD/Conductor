"""Actual Nautilus decoding follows config annotations, not field names."""

from decimal import Decimal

import pytest
from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.data import BarType
from nautilus_trader.model.identifiers import InstrumentId

from trading_node.runtime import _build_strategy_config


class BespokeConfig(StrategyConfig, frozen=True):
    asset: InstrumentId
    barspec: BarType
    quantity: Decimal
    levels: list[Decimal]
    enabled: bool = False
    count: int = 0
    note: str | None = None


def test_custom_field_names_and_nested_values_are_decoded_by_the_class():
    config = _build_strategy_config(
        BespokeConfig,
        {
            "asset": "ETHUSDT-LINEAR.BYBIT",
            "barspec": "ETHUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL",
            "quantity": "1.25",
            "levels": ["0.5", "1.75"],
            "enabled": False,
            "count": 0,
            "note": None,
        },
    )
    assert isinstance(config.asset, InstrumentId)
    assert isinstance(config.barspec, BarType)
    assert config.quantity == Decimal("1.25")
    assert config.levels == [Decimal("0.5"), Decimal("1.75")]
    assert config.enabled is False and config.count == 0 and config.note is None
    assert not hasattr(config, "trade_size")


def test_actual_config_class_rejects_missing_and_unknown_fields():
    with pytest.raises(Exception):
        _build_strategy_config(BespokeConfig, {})
    with pytest.raises(Exception):
        _build_strategy_config(BespokeConfig, {"invented": 1})
