"""Static strategy-config discovery. Never imports or executes strategy modules."""

from __future__ import annotations

import ast
import copy
from decimal import Decimal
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
        value = _literal(node.args[0], constants, seen)
        if constructor == "Decimal":
            return str(Decimal(str(value)))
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
        return {
            "anyOf": [_annotation(node.left, aliases), _annotation(node.right, aliases)]
        }
    if isinstance(node, ast.Subscript):
        kind = _name(node.value)
        args = (
            list(node.slice.elts) if isinstance(node.slice, ast.Tuple) else [node.slice]
        )
        if kind in {"Optional", "Union"}:
            variants = [_annotation(arg, aliases) for arg in args]
            if kind == "Optional":
                variants.append({"type": "null"})
            return {"anyOf": variants}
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
                    schema[names[keyword.arg]] = ast.literal_eval(keyword.value)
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
    # Common import aliases (e.g. InstrumentId as Id) do not require live imports.
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = ast.Name(id=alias.name)
    if "CONDUCTOR_CONFIG_SCHEMA" in constants:
        descriptor = _literal(constants["CONDUCTOR_CONFIG_SCHEMA"], constants)
        check_schema_descriptor(descriptor)
        return copy.deepcopy(descriptor)
    properties: dict[str, Any] = {}
    required: set[str] = set()
    visited: set[str] = set()

    def visit(name: str) -> None:
        if name in visited:
            raise SchemaDiscoveryError("Cyclic config inheritance.")
        if name not in classes:
            raise SchemaDiscoveryError(
                f"Cannot resolve config base {name!r} from this artifact."
            )
        visited.add(name)
        cls = classes[name]
        for base in cls.bases:
            base_name = _name(base)
            if base_name != "StrategyConfig":
                visit(base_name)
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
                    schema["default"] = _literal(field.value, constants)
                except (ValueError, TypeError, SyntaxError):
                    schema["runtimeDefault"] = True
            properties[name] = schema
        visited.remove(cls.name)

    try:
        visit(config_class)
    except (ValueError, TypeError, SyntaxError) as exc:
        raise SchemaDiscoveryError(
            f"{exc} Supply a literal CONDUCTOR_CONFIG_SCHEMA for this config."
        ) from exc
    return {
        "version": SCHEMA_VERSION,
        "type": "object",
        "properties": properties,
        "required": sorted(required),
    }


def check_schema_descriptor(schema: Any) -> None:
    """Reject incomplete or unsupported explicit descriptors instead of guessing."""
    if (
        not isinstance(schema, dict)
        or schema.get("version") != SCHEMA_VERSION
        or schema.get("type") != "object"
        or not isinstance(schema.get("properties"), dict)
        or not isinstance(schema.get("required"), list)
    ):
        raise SchemaDiscoveryError(
            "CONDUCTOR_CONFIG_SCHEMA needs version=1, type=object, properties and required."
        )
    if not all(isinstance(key, str) for key in schema["required"]) or not set(
        schema["required"]
    ) <= set(schema["properties"]):
        raise SchemaDiscoveryError("Required fields must exist in schema properties.")

    def check(field):
        if not isinstance(field, dict):
            raise SchemaDiscoveryError("Each field descriptor must be an object.")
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
            "pattern",
            "properties",
            "required",
        }
        if set(field) - allowed:
            raise SchemaDiscoveryError("Unsupported config schema keywords.")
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
        for child in field.get("anyOf", []):
            check(child)
        if "items" in field:
            check(field["items"])
        if isinstance(field.get("additionalProperties"), dict):
            check(field["additionalProperties"])
        for child in field.get("properties", {}).values():
            check(child)

    for field in schema["properties"].values():
        check(field)


def schema_defaults(schema: dict[str, Any]) -> dict[str, Any]:
    return {
        key: copy.deepcopy(field["default"])
        for key, field in schema.get("properties", {}).items()
        if "default" in field
    }
