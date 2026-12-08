"""Discover strategy metadata from a local or cloud artifact."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shared.artifacts import ArtifactLocation
from shared.artifacts import ArtifactStoreError
from shared.artifacts import materialize
from app.services.config_schema import discover_config_schema, schema_defaults


@dataclass(frozen=True)
class DiscoveredStrategy:
    slug: str
    name: str
    description: str | None
    module: str
    class_name: str
    config_class: str
    default_config: dict[str, Any]
    requires_market_data: bool
    config_schema: dict[str, Any]
    source_url: str
    source_path: str

    @property
    def source_uri(self) -> str:
        return f"{self.source_url}/{self.source_path}"


def _normalize_slug_from_path(source_path: str) -> str:
    name = source_path.strip().replace("\\", "/").split("/")[-1]
    if name.endswith(".py"):
        name = name[:-3]
    if not name or name.startswith("_") or not name.isidentifier():
        raise ValueError(
            f"Invalid strategy path '{source_path}'. "
            "File stem must be a Python identifier (e.g. running_ping.py).",
        )
    return name


def discover_strategy_from_file(filename: str) -> DiscoveredStrategy:
    """Shorthand: register from repo ``strategies/<filename>``."""
    return discover_strategy_from_location(ArtifactLocation.local_strategies(filename))


def discover_strategy_from_location(location: ArtifactLocation) -> DiscoveredStrategy:
    """
    Materialize artifact (local / S3 / GCS) and extract Strategy + StrategyConfig.
    """
    slug = _normalize_slug_from_path(location.source_path)
    try:
        path = materialize(location)
    except ArtifactStoreError as exc:
        raise FileNotFoundError(str(exc)) from exc

    source = path.read_text(encoding="utf-8")
    class_name, config_class = _find_classes_via_ast(source, slug)
    description = _module_docstring(source)

    config_schema = discover_config_schema(source, config_class)
    default_config = schema_defaults(config_schema)
    requires_market_data = any(
        name in config_schema["properties"] for name in ("instrument_id", "bar_type")
    ) or any(
        field.get("format") in {"instrument-id", "bar-type"}
        for field in config_schema["properties"].values()
    )
    module_name = f"strategies.{slug}"

    return DiscoveredStrategy(
        slug=slug,
        name=class_name,
        description=description,
        module=module_name,
        class_name=class_name,
        config_class=config_class,
        default_config=default_config,
        config_schema=config_schema,
        requires_market_data=requires_market_data,
        source_url=location.source_url,
        source_path=location.source_path,
    )


def _module_docstring(source: str) -> str | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    doc = ast.get_docstring(tree)
    if not doc:
        return None
    return doc.strip().split("\n\n")[0].strip()


def _find_classes_via_ast(source: str, slug: str) -> tuple[str, str]:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError(f"Cannot parse strategy source for '{slug}': {exc}") from exc

    strategy_classes: list[str] = []
    config_classes: list[str] = []

    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        base_names = {_base_name(b) for b in node.bases}
        if "Strategy" in base_names:
            strategy_classes.append(node.name)
        if "StrategyConfig" in base_names or any(
            name in config_classes for name in base_names
        ):
            config_classes.append(node.name)

    if not strategy_classes:
        raise ValueError(f"No Strategy subclass found in '{slug}'")
    if not config_classes:
        config_classes = [f"{strategy_classes[0]}Config"]

    strategy_name = strategy_classes[0]
    preferred = f"{strategy_name}Config"
    config_name = preferred if preferred in config_classes else config_classes[0]
    return strategy_name, config_name


def _base_name(base: ast.expr) -> str:
    if isinstance(base, ast.Name):
        return base.id
    if isinstance(base, ast.Attribute):
        return base.attr
    return ""
