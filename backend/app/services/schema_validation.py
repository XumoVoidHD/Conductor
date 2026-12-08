"""Validation for the versioned JSON-schema subset emitted by config discovery."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import math
import re
from typing import Any


class ConfigValidationError(ValueError):
    pass


def validate_value(value: Any, schema: dict[str, Any], path: str) -> None:
    def invalid(message):
        raise ConfigValidationError(f"{path} {message}")

    if "anyOf" in schema:
        for variant in schema["anyOf"]:
            try:
                validate_value(value, variant, path)
                break
            except ConfigValidationError:
                pass
        else:
            invalid("does not match its declared config type.")
    if "enum" in schema and not any(
        type(value) is type(item) and value == item for item in schema["enum"]
    ):
        invalid("must be one of its declared choices.")
    kind = schema.get("type")
    valid = {
        "string": isinstance(value, str),
        "integer": type(value) is int,
        "number": type(value) is int or (type(value) is float and math.isfinite(value)),
        "boolean": type(value) is bool,
        "array": isinstance(value, list),
        "object": isinstance(value, dict),
        "null": value is None,
    }
    if kind and not valid.get(kind, False):
        invalid(f"must be {kind}.")
    numeric = value if type(value) in {int, float} else None
    if schema.get("format") == "decimal" and isinstance(value, str):
        try:
            numeric = Decimal(value)
            if not numeric.is_finite():
                raise ValueError
        except (InvalidOperation, TypeError, ValueError):
            invalid("must be a finite decimal string.")
    if numeric is not None:
        for key, compare in [
            ("minimum", lambda a, b: a >= b),
            ("exclusiveMinimum", lambda a, b: a > b),
            ("maximum", lambda a, b: a <= b),
            ("exclusiveMaximum", lambda a, b: a < b),
        ]:
            if key in schema and not compare(numeric, Decimal(str(schema[key]))):
                invalid(f"violates {key}={schema[key]}.")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            invalid("is shorter than the declared minimum length.")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            invalid("is longer than the declared maximum length.")
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            invalid("does not match its declared pattern.")
        if schema.get("format") == "instrument-id" and not re.fullmatch(
            r"[^\s]+\.[A-Z][A-Z0-9_]*", value
        ):
            invalid(
                "must be a full Nautilus instrument ID (e.g. BTCUSDT-LINEAR.BYBIT)."
            )
        if schema.get("format") == "bar-type" and not re.fullmatch(
            r"[^\s]+-[1-9][0-9]*-(TICK|SECOND|MINUTE|HOUR|DAY|WEEK|MONTH)-(LAST|BID|ASK|MID)-(EXTERNAL|INTERNAL)",
            value,
        ):
            invalid(
                "must be a full Nautilus bar type with interval, price type and source."
            )
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or (
            "maxItems" in schema and len(value) > schema["maxItems"]
        ):
            invalid("violates its declared array length.")
        for index, item in enumerate(value):
            validate_value(item, schema.get("items", {}), f"{path}[{index}]")
    if isinstance(value, dict):
        if len(value) < schema.get("minProperties", 0) or (
            "maxProperties" in schema and len(value) > schema["maxProperties"]
        ):
            invalid("violates its declared mapping size.")
        properties = schema.get("properties", {})
        for field in schema.get("required", []):
            if field not in value:
                raise ConfigValidationError(
                    f"{path}.{field} is required by the strategy config."
                )
        for field, item in value.items():
            if field in properties:
                validate_value(item, properties[field], f"{path}.{field}")
            elif schema.get("additionalProperties") is False:
                raise ConfigValidationError(
                    f"{path}.{field} is not declared in the strategy config."
                )
            elif isinstance(schema.get("additionalProperties"), dict):
                validate_value(item, schema["additionalProperties"], f"{path}.{field}")


def has_format(field: dict[str, Any], name: str) -> bool:
    return (
        field.get("format") == name
        or any(has_format(variant, name) for variant in field.get("anyOf", []))
        or (isinstance(field.get("items"), dict) and has_format(field["items"], name))
        or (
            isinstance(field.get("additionalProperties"), dict)
            and has_format(field["additionalProperties"], name)
        )
    )


def formatted_values(value: Any, field: dict[str, Any], name: str) -> list[str]:
    if value is None:
        return []
    result = [value] if isinstance(value, str) and field.get("format") == name else []
    for variant in field.get("anyOf", []):
        try:
            validate_value(value, variant, "value")
        except ConfigValidationError:
            continue
        result.extend(formatted_values(value, variant, name))
    if isinstance(value, list):
        for item in value:
            result.extend(formatted_values(item, field.get("items", {}), name))
    if isinstance(value, dict):
        for key, item in value.items():
            child = field.get("properties", {}).get(
                key, field.get("additionalProperties", {})
            )
            if isinstance(child, dict):
                result.extend(formatted_values(item, child, name))
    return result


def config_instruments(config: dict[str, Any], schema: dict[str, Any]) -> list[str]:
    """All non-null instrument/bar fields, including typed collections and unions."""
    result: list[str] = []
    for key, field in schema["properties"].items():
        value = config.get(key)
        instruments = formatted_values(value, field, "instrument-id")
        bars = formatted_values(value, field, "bar-type")
        if key == "instrument_id" and isinstance(value, str):
            instruments.append(value)
        if key == "bar_type" and isinstance(value, str):
            bars.append(value)
        instruments.extend(bar.split("@", 1)[0].rsplit("-", 4)[0] for bar in bars)
        for instrument in instruments:
            if instrument and instrument not in result:
                result.append(instrument)
    return result


def validate_config(config: dict[str, Any], schema: dict[str, Any]) -> None:
    import json

    try:
        json.dumps(config, allow_nan=False)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ConfigValidationError(
            "Configuration must contain finite JSON values."
        ) from exc
    validate_value(config, schema, "config")
    properties = schema["properties"]
    instruments = [
        key
        for key, field in properties.items()
        if has_format(field, "instrument-id") and isinstance(config.get(key), str)
    ]
    bars = [
        key
        for key, field in properties.items()
        if has_format(field, "bar-type") and isinstance(config.get(key), str)
    ]
    if len(instruments) == len(bars) == 1 and not config[bars[0]].startswith(
        config[instruments[0]] + "-"
    ):
        raise ConfigValidationError(
            f"config.{bars[0]} must match config.{instruments[0]}."
        )
