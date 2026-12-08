"""Static strategy-config discovery. Never imports or executes strategy modules."""

from __future__ import annotations

import ast
import copy
from decimal import Decimal, InvalidOperation
from typing import Any

SCHEMA_VERSION = 1


class SchemaDiscoveryError(ValueError):
    """The artifact must supply a literal CONDUCTOR_CONFIG_SCHEMA descriptor."""


def _name(node: ast.AST) -> str:
    return ast.unparse(node).split(".")[-1]


def _literal(
    node: ast.AST, constants: dict[str, ast.AST], seen: set[str] | None = None
) -> Any:
    if isinstance(node, ast.Name) and node.id in constants:
        seen = set(seen or ())
        if node.id in seen:
            raise ValueError("cyclic constant")
        return _literal(constants[node.id], constants, seen | {node.id})
    if isinstance(node, ast.Call) and len(node.args) == 1 and not node.keywords:
        constructor = _name(node.func)
        resolved = set()
        while (
            constructor in constants
            and isinstance(constants[constructor], ast.Name)
            and constructor not in resolved
        ):
            resolved.add(constructor)
            constructor = constants[constructor].id
        value = _literal(node.args[0], constants, seen)
        if constructor == "Decimal":
            try:
                return str(Decimal(str(value)))
            except InvalidOperation as exc:
                raise SchemaDiscoveryError(
                    "Invalid Decimal default in the config class."
                ) from exc
        if constructor in {"InstrumentId", "BarType"} or (
            isinstance(node.func, ast.Attribute) and node.func.attr == "from_str"
        ):
            if isinstance(value, str):
                return value
    return ast.literal_eval(node)


def _annotation(node: ast.AST, aliases: dict[str, ast.AST]) -> dict[str, Any]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return _annotation(ast.parse(node.value, mode="eval").body, aliases)
    if isinstance(node, ast.Name) and node.id in aliases:
        return _annotation(
            aliases[node.id], {k: v for k, v in aliases.items() if k != node.id}
        )
    if isinstance(node, ast.Constant) and node.value is None:
        return {"type": "null"}
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        variants = [_annotation(node.left, aliases), _annotation(node.right, aliases)]
        return {
            "anyOf": [
                leaf
                for variant in variants
                for leaf in (
                    variant["anyOf"] if set(variant) == {"anyOf"} else [variant]
                )
            ]
        }
    if isinstance(node, ast.Subscript):
        kind = _name(node.value)
        if kind in aliases and isinstance(aliases[kind], ast.Name):
            kind = aliases[kind].id
        args = (
            list(node.slice.elts) if isinstance(node.slice, ast.Tuple) else [node.slice]
        )
        if kind in {"Optional", "Union"}:
            variants = [_annotation(arg, aliases) for arg in args]
            if kind == "Optional":
                variants.append({"type": "null"})
            return {
                "anyOf": [
                    leaf
                    for variant in variants
                    for leaf in (
                        variant["anyOf"] if set(variant) == {"anyOf"} else [variant]
                    )
                ]
            }
        if kind == "Literal":
            values = [ast.literal_eval(arg) for arg in args]
            return {"enum": values}
        if kind in {"list", "List", "Sequence"}:
            return {"type": "array", "items": _annotation(args[0], aliases)}
        if kind in {"dict", "Dict", "Mapping"}:
            if _name(args[0]) != "str":
                raise SchemaDiscoveryError("Config mapping keys must be strings.")
            return {
                "type": "object",
                "additionalProperties": _annotation(args[1], aliases),
            }
        if kind == "Annotated":
            schema = _annotation(args[0], aliases)
            for metadata in args[1:]:
                if not isinstance(metadata, ast.Call) or _name(metadata.func) not in {
                    "Meta",
                    "Field",
                }:
                    raise SchemaDiscoveryError("Unsupported Annotated metadata.")
                names = {
                    "gt": "exclusiveMinimum",
                    "ge": "minimum",
                    "lt": "exclusiveMaximum",
                    "le": "maximum",
                    "min_length": "minLength",
                    "max_length": "maxLength",
                    "pattern": "pattern",
                    "description": "description",
                }
                for keyword in metadata.keywords:
                    if keyword.arg not in names:
                        raise SchemaDiscoveryError(
                            f"Unsupported constraint {keyword.arg}."
                        )
                    key = names[keyword.arg]
                    if keyword.arg in {"min_length", "max_length"}:
                        def apply_length(target):
                            if "anyOf" in target:
                                for variant in target["anyOf"]:
                                    apply_length(variant)
                            elif target.get("type") != "null":
                                suffix = {"array": "Items", "object": "Properties"}.get(
                                    target.get("type"), "Length"
                                )
                                prefix = "min" if keyword.arg == "min_length" else "max"
                                target[prefix + suffix] = ast.literal_eval(keyword.value)
                        apply_length(schema)
                        continue
                    schema[key] = ast.literal_eval(keyword.value)
            return schema
    kind = _name(node)
    types = {
        "str": {"type": "string"},
        "int": {"type": "integer"},
        "float": {"type": "number"},
        "bool": {"type": "boolean"},
        "Decimal": {"type": "string", "format": "decimal"},
        "InstrumentId": {"type": "string", "format": "instrument-id"},
        "BarType": {"type": "string", "format": "bar-type"},
        "PositiveInt": {"type": "integer", "minimum": 1},
        "PositiveFloat": {"type": "number", "exclusiveMinimum": 0},
        "NonNegativeInt": {"type": "integer", "minimum": 0},
        "Any": {},
    }
    if kind in types:
        return dict(types[kind])
    raise SchemaDiscoveryError(f"Unsupported config annotation {ast.unparse(node)!r}.")


def discover_config_schema(source: str, config_class: str) -> dict[str, Any]:
    """Describe declared fields, including same-file inherited fields and required inputs."""
    tree = ast.parse(source)
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    constants = {
        target.id: node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    constants.update(
        {
            node.target.id: node.value
            for node in tree.body
            if isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        }
    )
    aliases = {
        node.name.id: node.value
        for node in tree.body
        if isinstance(node, ast.TypeAlias)
    }
    # Classic type aliases are resolved only when referenced in an annotation.
    aliases.update(
        {
            name: value
            for name, value in constants.items()
            if isinstance(value, (ast.Name, ast.Subscript, ast.BinOp))
        }
    )
    # Common import aliases (e.g. InstrumentId as Id) do not require live imports.
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = ast.Name(id=alias.name)
    if "CONDUCTOR_CONFIG_SCHEMA" in constants:
        descriptor = _literal(constants["CONDUCTOR_CONFIG_SCHEMA"], constants)
        check_schema_descriptor(descriptor)
        descriptor = copy.deepcopy(descriptor)
        descriptor.setdefault("additionalProperties", False)
        return descriptor
    properties: dict[str, Any] = {}
    required: set[str] = set()

    def mro(name: str, stack=()) -> list[str]:
        if name in stack:
            raise SchemaDiscoveryError("Cyclic config inheritance.")
        if name == "StrategyConfig":
            return []
        if name not in classes:
            raise SchemaDiscoveryError(
                f"Cannot resolve config base {name!r} from this artifact."
            )
        bases = []
        for base in classes[name].bases:
            base_name = _name(base)
            if base_name in aliases and isinstance(aliases[base_name], ast.Name):
                base_name = aliases[base_name].id
            if base_name != "StrategyConfig":
                bases.append(base_name)
        sequences = [mro(base, (*stack, name)) for base in bases] + [list(bases)]
        result = [name]
        while any(sequences):
            sequences = [items for items in sequences if items]
            candidate = next(
                (
                    items[0]
                    for items in sequences
                    if all(items[0] not in other[1:] for other in sequences)
                ),
                None,
            )
            if candidate is None:
                raise SchemaDiscoveryError("Inconsistent config inheritance order.")
            result.append(candidate)
            for items in sequences:
                if items[0] == candidate:
                    items.pop(0)
        return result

    def visit(name: str) -> None:
        cls = classes[name]
        for field in cls.body:
            if not isinstance(field, ast.AnnAssign) or not isinstance(
                field.target, ast.Name
            ):
                continue
            if (
                isinstance(field.annotation, ast.Subscript)
                and _name(field.annotation.value) == "ClassVar"
            ):
                continue
            name = field.target.id
            schema = _annotation(field.annotation, aliases)
            if field.value is None:
                required.add(name)
            else:
                required.discard(name)
                try:
                    schema["default"] = _literal(field.value, {**constants, **aliases})
                except SchemaDiscoveryError:
                    raise
                except (ValueError, TypeError, SyntaxError):
                    schema["runtimeDefault"] = True
            properties[name] = schema

    try:
        for name in reversed(mro(config_class)):
            visit(name)
    except (ValueError, TypeError, SyntaxError) as exc:
        raise SchemaDiscoveryError(
            f"{exc} Supply a literal CONDUCTOR_CONFIG_SCHEMA for this config."
        ) from exc
    result = {
        "version": SCHEMA_VERSION,
        "type": "object",
        "properties": properties,
        "required": sorted(required),
        "additionalProperties": False,
    }
    check_schema_descriptor(result)
    return result


def check_schema_descriptor(schema: Any) -> None:
    """Validate our supported subset, including defaults, before persisting metadata."""
    import math
    import re
    import json
    from app.services.schema_validation import ConfigValidationError, validate_value

    if (
        not isinstance(schema, dict)
        or type(schema.get("version")) is not int
        or schema["version"] != SCHEMA_VERSION
        or schema.get("type") != "object"
        or not isinstance(schema.get("properties"), dict)
        or not isinstance(schema.get("required"), list)
    ):
        raise SchemaDiscoveryError(
            "CONDUCTOR_CONFIG_SCHEMA needs version=1, type=object, properties and required."
        )
    try:
        json.dumps(schema, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise SchemaDiscoveryError(
            "Config schema/defaults must contain JSON-compatible values. Supply an explicit descriptor for runtime-only defaults."
        ) from exc
    allowed = {
        "type",
        "format",
        "default",
        "runtimeDefault",
        "description",
        "enum",
        "anyOf",
        "items",
        "additionalProperties",
        "minimum",
        "exclusiveMinimum",
        "maximum",
        "exclusiveMaximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "minProperties",
        "maxProperties",
        "pattern",
        "properties",
        "required",
    }

    def check(field, depth=0):
        if depth > 20 or not isinstance(field, dict) or set(field) - allowed:
            raise SchemaDiscoveryError("Unsupported config schema descriptor.")
        if "type" in field and field["type"] not in {
            "string",
            "integer",
            "number",
            "boolean",
            "array",
            "object",
            "null",
        }:
            raise SchemaDiscoveryError("Unsupported config field type.")
        if field.get("format") not in {None, "decimal", "instrument-id", "bar-type"}:
            raise SchemaDiscoveryError("Unsupported config field format.")
        for key in ("minimum", "exclusiveMinimum", "maximum", "exclusiveMaximum"):
            if key in field and (
                type(field[key]) not in {int, float}
                or (type(field[key]) is float and not math.isfinite(field[key]))
            ):
                raise SchemaDiscoveryError(f"{key} must be a finite number.")
        for key in (
            "minLength",
            "maxLength",
            "minItems",
            "maxItems",
            "minProperties",
            "maxProperties",
        ):
            if key in field and (type(field[key]) is not int or field[key] < 0):
                raise SchemaDiscoveryError(f"{key} must be a non-negative integer.")
        if "pattern" in field:
            try:
                re.compile(field["pattern"])
            except (TypeError, re.error) as exc:
                raise SchemaDiscoveryError("Invalid config field pattern.") from exc
        if "enum" in field and (
            not isinstance(field["enum"], list) or not field["enum"]
        ):
            raise SchemaDiscoveryError("enum must contain at least one choice.")
        if "enum" in field and any(
            item is not None and type(item) not in {str, int, float, bool}
            for item in field["enum"]
        ):
            raise SchemaDiscoveryError(
                "enum choices must be strings, numbers, booleans or null."
            )
        if "anyOf" in field:
            if not isinstance(field["anyOf"], list) or not field["anyOf"]:
                raise SchemaDiscoveryError("anyOf must contain field descriptors.")
            for child in field["anyOf"]:
                check(child, depth + 1)
        if "items" in field:
            check(field["items"], depth + 1)
        if "properties" in field:
            if not isinstance(field["properties"], dict):
                raise SchemaDiscoveryError("properties must be an object.")
            for name, child in field["properties"].items():
                if not isinstance(name, str):
                    raise SchemaDiscoveryError("Field names must be strings.")
                check(child, depth + 1)
        if "required" in field and (
            not isinstance(field["required"], list)
            or not all(isinstance(key, str) for key in field["required"])
            or not set(field["required"]) <= set(field.get("properties", {}))
        ):
            raise SchemaDiscoveryError(
                "Required fields must exist in schema properties."
            )
        extra = field.get("additionalProperties", True)
        if isinstance(extra, dict):
            check(extra, depth + 1)
        elif type(extra) is not bool:
            raise SchemaDiscoveryError(
                "additionalProperties must be a boolean or field descriptor."
            )
        if "default" in field:
            try:
                validate_value(field["default"], field, "default")
            except ConfigValidationError as exc:
                raise SchemaDiscoveryError(str(exc)) from exc

    check({key: value for key, value in schema.items() if key != "version"})


def schema_defaults(schema: dict[str, Any]) -> dict[str, Any]:
    return {
        key: copy.deepcopy(field["default"])
        for key, field in schema.get("properties", {}).items()
        if "default" in field
    }
