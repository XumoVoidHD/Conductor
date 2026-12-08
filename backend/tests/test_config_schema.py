"""Configuration discovery describes source, never strategy names or market-data flags."""

import pytest

from app.services.config_schema import (
    SchemaDiscoveryError,
    discover_config_schema,
    schema_defaults,
)
from app.services.strategy_discovery import discover_strategy_from_file


def test_read_only_custom_strategy_and_required_fields():
    source = """
raise RuntimeError("This module must never be executed by discovery")
class UnnamedObserverConfig(StrategyConfig):
    instrument_id: InstrumentId
    bar_type: BarType
    enabled: bool = False
    note: str | None = None
"""
    schema = discover_config_schema(source, "UnnamedObserverConfig")
    assert schema["required"] == ["bar_type", "instrument_id"]
    assert set(schema["properties"]) == {"instrument_id", "bar_type", "enabled", "note"}
    assert schema["properties"]["instrument_id"]["format"] == "instrument-id"
    assert schema_defaults(schema) == {"enabled": False, "note": None}


def test_custom_quantity_and_local_inheritance():
    source = """
from decimal import Decimal as Size
class BaseConfig(StrategyConfig):
    quantity: Size
    period: PositiveInt = 12
class CustomConfig(BaseConfig):
    period: int = 0
    labels: list[str] = []
    options: dict[str, float] = {}
    threshold: Annotated[float, Meta(ge=0, lt=1)] = 0.5
"""
    schema = discover_config_schema(source, "CustomConfig")
    assert schema["required"] == ["quantity"]
    assert schema["properties"]["quantity"] == {"type": "string", "format": "decimal"}
    assert schema["properties"]["period"] == {"type": "integer", "default": 0}
    assert schema["properties"]["labels"]["items"] == {"type": "string"}
    assert schema["properties"]["threshold"]["exclusiveMaximum"] == 1
    assert "trade_size" not in schema["properties"]


def test_defaults_required_and_runtime_defaults():
    schema = discover_config_schema(
        """
class C(StrategyConfig):
    quantity: Decimal = Decimal("0.25")
    enabled: bool = False
    counter: int = 0
    text: str = ""
    dynamic: str = make_runtime_value()
    mode: Literal["a", "b"] = "a"
""",
        "C",
    )
    assert schema["required"] == []
    assert schema_defaults(schema) == {
        "quantity": "0.25",
        "enabled": False,
        "counter": 0,
        "text": "",
        "mode": "a",
    }
    assert schema["properties"]["dynamic"]["runtimeDefault"] is True


@pytest.mark.parametrize(
    "source",
    [
        "class C(ExternalConfig):\n    x: int",
        "class C(StrategyConfig):\n    x: ExternalType",
    ],
)
def test_unknown_types_require_explicit_schema(source):
    with pytest.raises(SchemaDiscoveryError, match="CONDUCTOR_CONFIG_SCHEMA"):
        discover_config_schema(source, "C")


def test_explicit_descriptor_for_external_base():
    schema = discover_config_schema(
        """
CONDUCTOR_CONFIG_SCHEMA = {"version": 1, "type": "object", "properties": {"quantity": {"type": "string", "format": "decimal"}}, "required": ["quantity"]}
class C(ExternalConfig):
    pass
""",
        "C",
    )
    assert schema["required"] == ["quantity"]


def test_builtin_fields_come_from_config_class():
    assert (
        discover_strategy_from_file("running_ping.py").config_schema["properties"] == {}
    )
    bars = discover_strategy_from_file("ping_bars.py")
    assert set(bars.config_schema["properties"]) == {"instrument_id", "bar_type"}
    ema = discover_strategy_from_file("ema_cross.py")
    assert "trade_size" in ema.config_schema["required"]
    hello = discover_strategy_from_file("hello_bars.py")
    assert hello.config_schema["properties"]["trade_size"]["default"] == "100000"


def test_registration_uses_actual_constructor_config_with_aliases_and_inheritance(
    tmp_path,
):
    from unittest.mock import patch
    from app.services.strategy_discovery import discover_strategy_from_location
    from shared.artifacts import ArtifactLocation

    source = """
from nautilus_trader.config import StrategyConfig as CfgBase
from nautilus_trader.trading.strategy import Strategy as StrategyBase
class CommonConfig(CfgBase):
    label: str = ""
class ActualParams(CommonConfig):
    quantity: Decimal
class Observer(StrategyBase):
    def __init__(self, config: ActualParams):
        pass
"""
    root = tmp_path / "strategies"
    root.mkdir()
    (root / "observer.py").write_text(source)
    with patch("shared.artifacts.store.REPO_ROOT", tmp_path):
        actual = discover_strategy_from_location(
            ArtifactLocation.local_strategies("observer.py")
        )
    assert actual.config_class == "ActualParams"
    assert actual.config_schema["required"] == ["quantity"]
    assert set(actual.config_schema["properties"]) == {"label", "quantity"}
