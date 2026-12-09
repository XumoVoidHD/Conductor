"""Operator command: safely refresh legacy schemas while preserving declared application defaults and all saved presets.

Run: python -m app.services.refresh_strategy_schemas [--slug my_strategy]
Without --slug, only registrations lacking a schema are refreshed.
"""

import argparse

from sqlalchemy import select

from app.core.database import SessionLocal
from app.db.models.strategy import DB_STRATEGY_SOURCE_URL, Strategy
from app.services.config_schema import discover_config_schema
from app.services.schema_validation import has_format
from shared.artifacts import ArtifactLocation, ArtifactStoreError, materialize


def refresh_schemas(factory=SessionLocal, *, slug=None) -> list[dict[str, str]]:
    results = []
    with factory() as db:
        query = select(Strategy)
        query = (
            query.where(Strategy.slug == slug)
            if slug
            else query.where(Strategy.config_schema.is_(None))
        )
        for strategy in db.scalars(query):
            try:
                if strategy.source_url == DB_STRATEGY_SOURCE_URL:
                    if not strategy.source_code:
                        raise ArtifactStoreError("Missing database strategy source_code")
                    source = strategy.source_code
                else:
                    location = ArtifactLocation.from_parts(
                        strategy.source_url, strategy.source_path
                    )
                    source = materialize(location).read_text(encoding="utf-8")
                schema = discover_config_schema(source, strategy.config_class)
                strategy.config_schema = schema
                # Preserve application overrides only for fields still declared by
                # the config class. Saved presets and worker snapshots are separate.
                strategy.default_config = {
                    key: value
                    for key, value in (strategy.default_config or {}).items()
                    if key in schema["properties"]
                }
                strategy.requires_market_data = any(
                    key in schema["properties"] for key in ("instrument_id", "bar_type")
                ) or any(
                    has_format(field, "instrument-id") or has_format(field, "bar-type")
                    for field in schema["properties"].values()
                )
                db.commit()
                results.append({"slug": strategy.slug, "status": "refreshed"})
            except (ValueError, OSError, ArtifactStoreError) as exc:
                db.rollback()
                results.append(
                    {
                        "slug": strategy.slug,
                        "status": "unavailable",
                        "reason": type(exc).__name__,
                    }
                )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slug")
    args = parser.parse_args()
    results = refresh_schemas(slug=args.slug)
    for result in results:
        print(
            f"{result['slug']}: {result['status']}"
            + (
                f" ({result['reason']}; update the artifact/config descriptor and retry)"
                if "reason" in result
                else ""
            )
        )
    raise SystemExit(
        1 if any(result["status"] != "refreshed" for result in results) else 0
    )


if __name__ == "__main__":
    main()
