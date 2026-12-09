"""Discover strategy metadata from a local or cloud artifact."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Any

from shared.artifacts import ArtifactLocation
from shared.artifacts import ArtifactStoreError
from shared.artifacts import materialize
from app.services.config_schema import discover_config_schema, schema_defaults
from app.services.schema_validation import has_format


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


def discover_strategy_from_source(
    source: str,
    slug: str,
    *,
    source_url: str,
    source_path: str,
) -> DiscoveredStrategy:
    """Extract Strategy + StrategyConfig metadata directly from Python source."""
    class_name, config_class = _find_classes_via_ast(source, slug)
    description = _module_docstring(source)

    config_schema = discover_config_schema(source, config_class)
    default_config = schema_defaults(config_schema)
    requires_market_data = any(
        name in config_schema["properties"] for name in ("instrument_id", "bar_type")
    ) or any(
        has_format(field, "instrument-id") or has_format(field, "bar-type")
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
        source_url=source_url,
        source_path=source_path,
    )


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
    return discover_strategy_from_source(
        source,
        slug,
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

    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    aliases = {
        alias.asname: alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.asname
    }

    def base_names(node):
        return {aliases.get(_base_name(base), _base_name(base)) for base in node.bases}

    strategy_classes: list[str] = []
    config_classes: list[str] = []
    for name, node in classes.items():
        bases = base_names(node)
        if "Strategy" in bases or any(base in strategy_classes for base in bases):
            strategy_classes.append(name)
        if "StrategyConfig" in bases or any(base in config_classes for base in bases):
            config_classes.append(name)
    parents = {base for name in strategy_classes for base in base_names(classes[name])}
    leaves = [name for name in strategy_classes if name not in parents]
    if len(leaves) != 1:
        raise ValueError(
            f"Artifact '{slug}' must declare exactly one runnable Strategy subclass."
        )
    strategy_name = leaves[0]
    strategy_node = classes[strategy_name]

    def constructor_config(node):
        for method in node.body:
            if (
                isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
                and method.name == "__init__"
            ):
                for arg in [
                    *method.args.posonlyargs,
                    *method.args.args,
                    *method.args.kwonlyargs,
                ]:
                    if arg.arg == "config" and arg.annotation is not None:
                        annotation = arg.annotation
                        if isinstance(annotation, ast.Constant) and isinstance(
                            annotation.value, str
                        ):
                            annotation = ast.parse(annotation.value, mode="eval").body
                        return _base_name(annotation) or None
        return None

    config_name = constructor_config(strategy_node)
    preferred = f"{strategy_name}Config"
    if config_name is None and preferred in classes:
        config_name = preferred
    if config_name is None:
        for base in strategy_node.bases:
            if _base_name(base) in classes:
                config_name = constructor_config(classes[_base_name(base)])
                if config_name:
                    break
    if config_name is None and len(config_classes) == 1:
        config_name = config_classes[0]
    if config_name is None:
        raise ValueError(
            f"Cannot determine the config class for '{strategy_name}'. Annotate its __init__(config: YourConfig) parameter."
        )
    return strategy_name, config_name


def _base_name(base: ast.expr) -> str:
    if isinstance(base, ast.Name):
        return base.id
    if isinstance(base, ast.Attribute):
        return base.attr
    return ""
