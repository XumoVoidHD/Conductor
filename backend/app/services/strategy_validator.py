"""Static AST security and structure validation for user-authored strategies."""
from __future__ import annotations

import ast
from dataclasses import dataclass

from app.core.errors import BadRequestError
from app.db.models.strategy import DB_STRATEGY_SOURCE_URL
from app.services.strategy_discovery import DiscoveredStrategy
from app.services.strategy_discovery import discover_strategy_from_source

MAX_SOURCE_BYTES = 65_536

ALLOWED_IMPORT_ROOTS = frozenset({
    "__future__",
    "collections",
    "dataclasses",
    "datetime",
    "decimal",
    "enum",
    "functools",
    "itertools",
    "math",
    "nautilus_trader",
    "numpy",
    "pandas",
    "statistics",
    "typing",
})

BLOCKED_CALLS = frozenset({
    "__import__",
    "breakpoint",
    "compile",
    "delattr",
    "dir",
    "eval",
    "exec",
    "globals",
    "input",
    "locals",
    "open",
    "setattr",
    "vars",
})

BLOCKED_IO_ATTRS = frozenset({
    "fromfile",
    "load",
    "read_clipboard",
    "read_csv",
    "read_excel",
    "read_feather",
    "read_fwf",
    "read_gbq",
    "read_hdf",
    "read_html",
    "read_json",
    "read_orc",
    "read_parquet",
    "read_pickle",
    "read_sas",
    "read_spss",
    "read_sql",
    "read_sql_query",
    "read_sql_table",
    "read_stata",
    "read_table",
    "read_xml",
    "save",
    "savetxt",
    "savez",
    "savez_compressed",
    "to_clipboard",
    "to_csv",
    "to_excel",
    "to_feather",
    "to_gbq",
    "to_hdf",
    "to_html",
    "to_json",
    "to_orc",
    "to_parquet",
    "to_pickle",
    "to_sql",
    "to_stata",
    "to_xml",
    "tofile",
})

SAFE_DUNDER_ATTRS = frozenset({"__init__"})


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    line: int | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "message": self.message,
            "line": self.line,
        }


@dataclass(frozen=True)
class StrategyValidationResult:
    valid: bool
    errors: list[ValidationIssue]
    discovered: DiscoveredStrategy | None = None


def _is_safe_attr_lookup(node: ast.Call) -> bool:
    if len(node.args) < 2:
        return False
    if any(isinstance(arg, ast.Starred) for arg in node.args[:2]):
        return False
    if any(kw.arg is None or kw.arg == "name" for kw in node.keywords):
        return False
    attr_arg = node.args[1]
    return (
        isinstance(attr_arg, ast.Constant)
        and isinstance(attr_arg.value, str)
        and not attr_arg.value.startswith("_")
    )


def _check_ast_security(tree: ast.AST) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for node in ast.walk(tree):
        lineno = getattr(node, "lineno", None)
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in ALLOWED_IMPORT_ROOTS:
                    issues.append(ValidationIssue(
                        "forbidden_import",
                        f"Import '{alias.name}' is not allowed.",
                        lineno,
                    ))
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0 or not node.module:
                issues.append(ValidationIssue(
                    "forbidden_import",
                    "Relative imports are not allowed.",
                    lineno,
                ))
            else:
                root = node.module.split(".", 1)[0]
                if root not in ALLOWED_IMPORT_ROOTS:
                    issues.append(ValidationIssue(
                        "forbidden_import",
                        f"Import from '{node.module}' is not allowed.",
                        lineno,
                    ))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            if name in BLOCKED_CALLS:
                issues.append(ValidationIssue(
                    "forbidden_builtin",
                    f"Call to '{name}()' is not allowed.",
                    lineno,
                ))
            elif name in {"getattr", "hasattr"} and not _is_safe_attr_lookup(node):
                issues.append(ValidationIssue(
                    "forbidden_builtin",
                    f"'{name}()' requires a static non-underscore string attribute name.",
                    lineno,
                ))
        elif isinstance(node, ast.Attribute):
            attr = node.attr
            if attr.startswith("__") and attr.endswith("__") and attr not in SAFE_DUNDER_ATTRS:
                issues.append(ValidationIssue(
                    "forbidden_attribute",
                    f"Dunder attribute '{attr}' is not allowed.",
                    lineno,
                ))
            elif attr in BLOCKED_IO_ATTRS:
                issues.append(ValidationIssue(
                    "forbidden_io",
                    f"Attribute '{attr}' is not allowed.",
                    lineno,
                ))
        elif isinstance(node, ast.Name):
            if node.id.startswith("__") and node.id.endswith("__"):
                issues.append(ValidationIssue(
                    "forbidden_name",
                    f"Dunder identifier '{node.id}' is not allowed.",
                    lineno,
                ))
    return issues


def validate_strategy_source(
    source: str,
    slug: str = "custom_strategy",
) -> StrategyValidationResult:
    """Validate strategy Python source without importing or executing it."""
    if not isinstance(source, str) or not source.strip():
        return StrategyValidationResult(
            valid=False,
            errors=[ValidationIssue("empty_source", "Strategy source_code must not be empty.")],
        )
    if "\x00" in source:
        return StrategyValidationResult(
            valid=False,
            errors=[ValidationIssue("invalid_source", "Strategy source_code contains null bytes.")],
        )
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        return StrategyValidationResult(
            valid=False,
            errors=[
                ValidationIssue(
                    "source_too_large",
                    f"Strategy source_code exceeds {MAX_SOURCE_BYTES} bytes.",
                )
            ],
        )

    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return StrategyValidationResult(
            valid=False,
            errors=[
                ValidationIssue(
                    "syntax_error",
                    f"Syntax error: {exc.msg}",
                    exc.lineno,
                )
            ],
        )

    issues = _check_ast_security(tree)
    if issues:
        return StrategyValidationResult(valid=False, errors=issues)

    try:
        discovered = discover_strategy_from_source(
            source,
            slug,
            source_url=DB_STRATEGY_SOURCE_URL,
            source_path=f"{slug}.py",
        )
    except ValueError as exc:
        return StrategyValidationResult(
            valid=False,
            errors=[ValidationIssue("discovery_error", str(exc))],
        )

    if not _is_strategy_config_subclass(tree, discovered.config_class):
        return StrategyValidationResult(
            valid=False,
            errors=[
                ValidationIssue(
                    "discovery_error",
                    f"Config class '{discovered.config_class}' must inherit from StrategyConfig.",
                )
            ],
        )

    return StrategyValidationResult(valid=True, errors=[], discovered=discovered)


def _is_strategy_config_subclass(tree: ast.Module, config_class: str) -> bool:
    """Verify ``config_class`` subclasses ``StrategyConfig`` via top-level AST defs."""
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    aliases = {
        alias.asname: alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.asname
    }

    def bases_of(cls_name: str) -> set[str]:
        cls_node = classes.get(cls_name)
        if cls_node is None:
            return set()
        out: set[str] = set()
        for base in cls_node.bases:
            raw = base.id if isinstance(base, ast.Name) else (base.attr if isinstance(base, ast.Attribute) else "")
            if raw:
                out.add(aliases.get(raw, raw))
        return out

    seen: set[str] = set()
    stack = [config_class]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        for base in bases_of(cur):
            if base == "StrategyConfig":
                return True
            if base in classes:
                stack.append(base)
    return False


def ensure_valid_strategy_source(source: str, slug: str) -> DiscoveredStrategy:
    """Validate source and return DiscoveredStrategy, or raise BadRequestError."""
    result = validate_strategy_source(source, slug)
    if not result.valid or result.discovered is None:
        first = result.errors[0] if result.errors else None
        prefix = f"Line {first.line}: " if first and first.line else ""
        detail = f"Invalid strategy source: {prefix}{first.message}" if first else "Invalid strategy source."
        raise BadRequestError(
            detail,
            code="invalid_strategy_source",
            meta={"validation_errors": [issue.to_dict() for issue in result.errors]},
        )
    return result.discovered
