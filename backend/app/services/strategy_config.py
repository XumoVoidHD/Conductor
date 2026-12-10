"""Validate built-in strategy inputs without importing trading worker dependencies."""

from decimal import Decimal, InvalidOperation
import re
from typing import Any

from app.core.errors import BadRequestError


def validate_strategy_config(
    slug: str,
    config: dict[str, Any],
    *,
    requires_market_data: bool,
    defaults: dict[str, Any] | None = None,
    schema: dict[str, Any] | None = None,
) -> None:
    if schema is not None:
        from app.services.schema_validation import (
            ConfigValidationError,
            validate_config,
        )

        try:
            validate_config(config, schema)
        except ConfigValidationError as exc:
            raise BadRequestError(str(exc)) from exc
    for key, default in (defaults or {}).items() if schema is None else []:
        if isinstance(default, (dict, list)) and not isinstance(
            config.get(key), type(default)
        ):
            raise BadRequestError(
                f"{key} must be a JSON {'object' if isinstance(default, dict) else 'array'}."
            )
    if requires_market_data and slug in {
        "hello_bars",
        "ema_cross",
        "rsi_cross",
        "ping_bars",
        "macd_cross",
        "bollinger_reversion",
        "donchian_breakout",
    }:
        instrument = config.get("instrument_id")
        bar = config.get("bar_type")
        if not isinstance(instrument, str) or not re.fullmatch(
            r"[^\s]+\.[A-Z][A-Z0-9_]*", instrument
        ):
            raise BadRequestError(
                "instrument_id must be a Nautilus ID such as BTCUSDT-LINEAR.BYBIT."
            )
        if not isinstance(bar, str) or not re.fullmatch(
            re.escape(instrument)
            + r"-[1-9][0-9]*-(TICK|SECOND|MINUTE|HOUR|DAY|WEEK|MONTH)-(LAST|BID|ASK|MID)-(EXTERNAL|INTERNAL)",
            bar,
        ):
            raise BadRequestError(
                "bar_type must match instrument_id and include interval, price type and source."
            )
    _sized_slugs = {
        "hello_bars",
        "ema_cross",
        "rsi_cross",
        "macd_cross",
        "bollinger_reversion",
        "donchian_breakout",
    }
    if slug in _sized_slugs and "trade_size" not in config:
        raise BadRequestError("trade_size is required.")
    if slug in _sized_slugs and "trade_size" in config:
        try:
            size = Decimal(str(config["trade_size"]))
            if not size.is_finite() or size <= 0:
                raise ValueError
        except (InvalidOperation, ValueError):
            raise BadRequestError(
                "trade_size must be a positive finite decimal."
            ) from None
    pairs = {
        "hello_bars": ("buy_after_bars", "sell_after_bars"),
        "ema_cross": ("fast_ema_period", "slow_ema_period"),
        "rsi_cross": ("fast_rsi_period", "slow_rsi_period"),
        "macd_cross": ("fast_period", "slow_period"),
    }
    if slug in pairs:
        first, second = pairs[slug]
        for field in (first, second):
            value = config.get(field)
            if type(value) is not int or value <= 0:
                raise BadRequestError(f"{field} must be a positive integer.")
        if config[first] >= config[second]:
            raise BadRequestError(f"{first} must be less than {second}.")
    if slug == "donchian_breakout":
        for field in ("entry_period", "exit_period"):
            value = config.get(field)
            if type(value) is not int or value <= 0:
                raise BadRequestError(f"{field} must be a positive integer.")
        if config["exit_period"] > config["entry_period"]:
            raise BadRequestError("exit_period must be less than or equal to entry_period.")
    for field in (
        ("request_historical_bars", "close_positions_on_stop") if schema is None else []
    ):
        if field in config and type(config[field]) is not bool:
            raise BadRequestError(f"{field} must be a boolean.")


def resolve_strategy_config(
    strategy, overrides: dict[str, Any] | None = None
) -> dict[str, Any]:
    """One merge/validation path for presets, deployment and historical runs."""
    from app.services.config_schema import schema_defaults

    schema = strategy.config_schema
    if schema is None:
        raise BadRequestError(
            "Strategy configuration schema is unavailable. Ask an administrator to refresh this registration from its artifact.",
            code="config_schema_unavailable",
        )
    config = {
        **schema_defaults(schema),
        **(strategy.default_config or {}),
        **(overrides or {}),
    }
    validate_strategy_config(
        strategy.slug,
        config,
        requires_market_data=strategy.requires_market_data,
        defaults=strategy.default_config,
        schema=schema,
    )
    return config
