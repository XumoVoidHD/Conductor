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
    macd = discover_strategy_from_file("macd_cross.py")
    assert macd.config_schema["properties"]["fast_period"]["default"] == 20
    assert macd.config_schema["properties"]["slow_period"]["default"] == 50
    assert macd.config_schema["properties"]["signal_period"]["default"] == 9
    bb = discover_strategy_from_file("bollinger_reversion.py")
    assert bb.config_schema["properties"]["bb_period"]["default"] == 50
    assert bb.config_schema["properties"]["bb_std"]["default"] == 2.5
    assert bb.config_schema["properties"]["exit_at_upper"]["default"] is False
    dc = discover_strategy_from_file("donchian_breakout.py")
    assert dc.config_schema["properties"]["entry_period"]["default"] == 40
    assert dc.config_schema["properties"]["exit_period"]["default"] == 20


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


def test_nullable_union_constraints_and_custom_legacy_named_fields():
    from types import SimpleNamespace
    from app.core.errors import BadRequestError
    from app.services.strategy_config import resolve_strategy_config

    schema = discover_config_schema(
        """
class C(StrategyConfig):
    tags: list[str] | None = []
    request_historical_bars: int = 100
    limit: Annotated[int | None, Meta(ge=1)] = None
""",
        "C",
    )
    strategy = SimpleNamespace(
        slug="arbitrary",
        config_schema=schema,
        default_config={"tags": [], "request_historical_bars": 100},
        requires_market_data=False,
    )
    assert resolve_strategy_config(strategy, {"tags": None})["tags"] is None
    assert resolve_strategy_config(strategy)["request_historical_bars"] == 100
    with pytest.raises(BadRequestError, match="minimum"):
        resolve_strategy_config(strategy, {"limit": 0})
    assert resolve_strategy_config(strategy, {"limit": 2})["limit"] == 2


@pytest.mark.parametrize("expression", ['Decimal("bad")', "{1, 2}", 'b"x"', "1+2j"])
def test_invalid_or_non_json_static_defaults_fail_cleanly(expression):
    annotation = "Decimal" if expression.startswith("Decimal") else "Any"
    with pytest.raises(SchemaDiscoveryError):
        discover_config_schema(
            f"class C(StrategyConfig):\n    value: {annotation} = {expression}", "C"
        )


def test_flat_unions_classic_aliases_and_python_mro():
    schema = discover_config_schema(
        """
from typing import Optional as Opt
from decimal import Decimal as D
Size: TypeAlias = D
class Root(StrategyConfig):
    count: int = 1
class A(Root):
    pass
class B(Root):
    count: int = 2
class C(A, B):
    value: str | int | None = None
    other: str | None | int = None
    quantity: Size = D("0.25")
    maybe: Opt[int] = None
""",
        "C",
    )
    assert schema["properties"]["count"]["default"] == 2
    assert len(schema["properties"]["value"]["anyOf"]) == 3
    assert len(schema["properties"]["other"]["anyOf"]) == 3
    assert schema["properties"]["quantity"]["default"] == "0.25"
    assert schema["properties"]["maybe"]["default"] is None


def test_nullable_multi_instrument_extraction_and_cross_checks():
    from app.services.schema_validation import config_instruments, validate_config

    schema = discover_config_schema(
        """
class C(StrategyConfig):
    first: InstrumentId | None = None
    second: InstrumentId | None = None
    barspec: BarType | None = None
""",
        "C",
    )
    config = {
        "first": "ETHUSDT-LINEAR.BYBIT",
        "second": "BTCUSDT-LINEAR.BYBIT",
        "barspec": "BTCUSDT-LINEAR.BYBIT-1-MINUTE-LAST-EXTERNAL",
    }
    validate_config(config, schema)
    assert config_instruments(config, schema) == [
        "ETHUSDT-LINEAR.BYBIT",
        "BTCUSDT-LINEAR.BYBIT",
    ]
    validate_config({"first": None, "second": None, "barspec": None}, schema)
    assert config_instruments({"first": None}, schema) == []


def test_typed_instrument_collections_are_loaded_without_inventing_fields():
    from app.services.schema_validation import (
        config_instruments,
        has_format,
        validate_config,
    )

    schema = discover_config_schema(
        "class C(StrategyConfig):\n    assets: list[InstrumentId]\n    venues: dict[str, InstrumentId] = {}",
        "C",
    )
    config = {
        "assets": ["ETHUSDT-LINEAR.BYBIT", "BTCUSDT-LINEAR.BYBIT"],
        "venues": {"extra": "SOLUSDT-LINEAR.BYBIT"},
    }
    validate_config(config, schema)
    assert has_format(schema["properties"]["assets"], "instrument-id")
    assert config_instruments(config, schema) == [
        "ETHUSDT-LINEAR.BYBIT",
        "BTCUSDT-LINEAR.BYBIT",
        "SOLUSDT-LINEAR.BYBIT",
    ]


def test_nullable_outer_constraints_cover_decimal_and_collection_variants():
    from app.services.schema_validation import ConfigValidationError, validate_config

    schema = discover_config_schema('''
class C(StrategyConfig):
    quantity: Annotated[Decimal | None, Meta(gt=0)] = None
    tags: Annotated[list[str] | None, Meta(min_length=1)] = None
    weights: Annotated[dict[str, int] | None, Meta(min_length=1)] = None
''', 'C')
    validate_config({'quantity': None, 'tags': None, 'weights': None}, schema)
    validate_config({'quantity': '0.1', 'tags': ['a'], 'weights': {'a': 1}}, schema)
    for invalid in [{'quantity': '-5'}, {'tags': []}, {'weights': {}}]:
        with pytest.raises(ConfigValidationError):
            validate_config(invalid, schema)


def test_non_identifier_constructor_annotation_uses_matching_config_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.strategy_discovery.materialize", lambda _: tmp_path / "custom.py")
    source = tmp_path / 'custom.py'
    source.write_text('''
class ObserverConfig(StrategyConfig):
    enabled: bool = True
class Observer(Strategy):
    def __init__(self, config: ObserverConfig | None):
        pass
''')
    assert discover_strategy_from_file(str(source)).config_class == 'ObserverConfig'
