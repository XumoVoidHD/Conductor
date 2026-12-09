"""Strategy Vault registration, listing, and access-grant business logic."""
from __future__ import annotations

import asyncio
import keyword
import re
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.database import run_db
from app.core.errors import BadRequestError
from app.core.errors import ConflictError
from app.core.errors import ForbiddenError
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.repositories.strategy_repository import StrategyRepository
from app.repositories.user_repository import UserRepository
from app.services.audit import UnchangedAuditResult
from app.services.audit import audited
from app.services.service_base import TenantServiceBase

logger = get_logger(__name__)


class StrategyService(TenantServiceBase):
    """Tenant-scoped Strategy Vault operations."""

    async def list_strategies(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        def _load_strategies(db: Session) -> list[dict[str, Any]]:
            rows = StrategyRepository(db).list_accessible_for_user(self._user_pk)
            return [StrategyRepository.to_api_dict(row) for row in rows]

        items = await run_db(self._session_factory, _load_strategies)
        total = len(items)
        page = items[offset : offset + limit]
        return {
            "strategies": page,
            "items": page,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(page) < total,
        }

    async def register_strategy(
        self,
        *,
        filename: str | None = None,
        source_url: str | None = None,
        source_path: str | None = None,
        source_code: str | None = None,
        slug: str | None = None,
        name: str | None = None,
        description: str | None = None,
        is_public: bool | None = None,
        allow_source_view: bool = False,
    ) -> dict[str, Any]:
        if source_code is not None:
            return await self.register_strategy_from_source(
                source_code=source_code,
                slug=slug or "",
                name=name,
                description=description,
                is_public=is_public,
                allow_source_view=allow_source_view,
            )

        from shared.artifacts import ArtifactLocation

        try:
            if filename:
                location = ArtifactLocation.local_strategies(filename)
            elif source_url and source_path:
                location = ArtifactLocation.from_parts(source_url, source_path)
            else:
                raise BadRequestError(
                    "Provide either filename, source_url + source_path, or source_code + slug.",
                )
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
        return await self.register_strategy_from_location(location)

    @staticmethod
    def _normalize_custom_slug(
        raw_slug: str,
        *,
        user_pk: uuid.UUID,
        is_global: bool,
    ) -> str:
        stem = (raw_slug or "").strip().lower()
        if stem.endswith(".py"):
            stem = stem[:-3]
        if "/" in stem or "\\" in stem or ".." in stem:
            raise BadRequestError("Invalid strategy slug.")
        stem = re.sub(r"[^a-z0-9_]+", "_", stem).strip("_")
        if not stem or stem[0].isdigit() or keyword.iskeyword(stem) or not stem.isidentifier():
            raise BadRequestError(
                "Strategy slug must form a valid Python identifier starting with a letter."
            )
        if is_global:
            if len(stem) > 64:
                raise BadRequestError("Strategy slug must be 64 characters or fewer.")
            return stem
        prefix = f"u_{user_pk.hex[:8]}_"
        if stem.startswith(prefix):
            final = stem[:64].rstrip("_")
        else:
            max_stem = 64 - len(prefix)
            final = f"{prefix}{stem[:max_stem].rstrip('_')}"
        if not final.isidentifier():
            raise BadRequestError("Strategy slug must be a valid Python identifier.")
        return final

    async def validate_source(
        self,
        *,
        source_code: str,
        slug: str | None = None,
    ) -> dict[str, Any]:
        from app.services.strategy_validator import validate_strategy_source

        candidate = (slug or "").strip().lower() or "custom_strategy"
        if candidate.endswith(".py"):
            candidate = candidate[:-3]
        candidate = re.sub(r"[^a-z0-9_]+", "_", candidate).strip("_") or "custom_strategy"
        if not candidate.isidentifier() or keyword.iskeyword(candidate):
            candidate = "custom_strategy"

        result = validate_strategy_source(source_code, candidate)
        discovered = result.discovered
        return {
            "valid": result.valid,
            "errors": [issue.to_dict() for issue in result.errors],
            "name": discovered.name if discovered else None,
            "description": discovered.description if discovered else None,
            "class_name": discovered.class_name if discovered else None,
            "config_class": discovered.config_class if discovered else None,
            "default_config": discovered.default_config if discovered else {},
            "config_schema": discovered.config_schema if discovered else None,
            "requires_market_data": discovered.requires_market_data if discovered else False,
        }

    @audited("strategy.register", "strategy")
    async def register_strategy_from_source(
        self,
        *,
        source_code: str,
        slug: str,
        name: str | None = None,
        description: str | None = None,
        is_public: bool | None = None,
        allow_source_view: bool = False,
    ) -> dict[str, Any]:
        from app.db.models.strategy import DB_STRATEGY_SOURCE_URL
        from app.db.models.user import UserRole
        from app.services.strategy_validator import ensure_valid_strategy_source

        if is_public is True and self._user_role != UserRole.ADMIN:
            raise ForbiddenError("Only admins can publish public strategies.")
        as_system = (self._user_role == UserRole.ADMIN) and (is_public is not False)
        final_slug = self._normalize_custom_slug(
            slug,
            user_pk=self._user_pk,
            is_global=as_system,
        )
        discovered = ensure_valid_strategy_source(source_code, final_slug)
        resolved_name = (name or "").strip() or discovered.name
        resolved_description = (
            description.strip() if isinstance(description, str) and description.strip() else discovered.description
        )

        def _persist(db: Session) -> dict[str, Any]:
            strategies = StrategyRepository(db)
            if strategies.get_by_slug(final_slug) is not None:
                raise ConflictError(f"Strategy slug '{final_slug}' already registered.")
            strategy = strategies.create(
                slug=final_slug,
                name=resolved_name,
                description=resolved_description,
                module=discovered.module,
                class_name=discovered.class_name,
                config_class=discovered.config_class,
                default_config=discovered.default_config,
                config_schema=discovered.config_schema,
                requires_market_data=discovered.requires_market_data,
                created_by_user_id=None if as_system else self._user_pk,
                is_global=as_system,
                source_url=DB_STRATEGY_SOURCE_URL,
                source_path=f"{final_slug}.py",
                source_code=source_code,
                allow_source_view=bool(allow_source_view),
            )
            return StrategyRepository.to_api_dict(strategy)

        return await run_db(self._session_factory, _persist)

    async def get_strategy_source(self, slug: str) -> dict[str, Any]:
        from app.db.models.strategy import DB_STRATEGY_SOURCE_URL
        from app.db.models.user import UserRole
        from shared.artifacts import ArtifactLocation, ArtifactStoreError, read_text

        def _load(db: Session) -> tuple[dict[str, Any], str | None, str, str]:
            strategy = StrategyRepository(db).get_accessible_by_slug(self._user_pk, slug)
            if strategy is None:
                raise NotFoundError(f"Unknown or inaccessible strategy '{slug}'.")
            is_owner = strategy.created_by_user_id == self._user_pk
            is_admin = self._user_role == UserRole.ADMIN
            if not (is_owner or is_admin or strategy.allow_source_view or strategy.is_readonly):
                raise ForbiddenError("Source code is private for this strategy.")
            can_edit = (
                not strategy.is_readonly
                and strategy.source_url == DB_STRATEGY_SOURCE_URL
                and (is_owner or (strategy.is_global and is_admin))
            )
            meta = {
                "slug": strategy.slug,
                "name": strategy.name,
                "version": strategy.version,
                "is_global": strategy.is_global,
                "allow_source_view": strategy.allow_source_view,
                "source_url": strategy.source_url,
                "is_readonly": bool(strategy.is_readonly),
                "can_edit": can_edit,
            }
            return meta, strategy.source_code, strategy.source_url, strategy.source_path

        meta, db_code, source_url, source_path = await run_db(self._session_factory, _load)
        if source_url == DB_STRATEGY_SOURCE_URL:
            if db_code is None:
                raise NotFoundError(f"Source code missing for strategy '{slug}'.")
            source_code = db_code
        else:
            try:
                source_code = await asyncio.to_thread(
                    read_text,
                    ArtifactLocation.from_parts(source_url, source_path),
                )
            except (ValueError, ArtifactStoreError) as exc:
                raise NotFoundError(f"Strategy artifact unavailable: {exc}") from exc

        return {**meta, "source_code": source_code}

    @audited("strategy.update", "strategy")
    async def update_strategy_source(
        self,
        slug: str,
        *,
        source_code: str,
        name: str | None = None,
        description: str | None = None,
        allow_source_view: bool | None = None,
    ) -> dict[str, Any]:
        from app.db.models.strategy import DB_STRATEGY_SOURCE_URL
        from app.db.models.user import UserRole
        from app.services.strategy_validator import ensure_valid_strategy_source

        discovered = ensure_valid_strategy_source(source_code, slug)

        def _update(db: Session) -> dict[str, Any]:
            repo = StrategyRepository(db)
            strategy = repo.get_accessible_by_slug(self._user_pk, slug)
            if strategy is None:
                raise NotFoundError(f"Unknown or inaccessible strategy '{slug}'.")
            is_owner = strategy.created_by_user_id == self._user_pk
            is_admin = self._user_role == UserRole.ADMIN
            if not (is_owner or (strategy.is_global and is_admin)):
                raise ForbiddenError("Only the strategy owner can update this strategy.")
            if strategy.is_readonly:
                raise ForbiddenError("Default/read-only strategies cannot be edited.")
            if strategy.source_url != DB_STRATEGY_SOURCE_URL:
                raise BadRequestError("Only database-backed strategies can be updated.")

            resolved_name = (name or "").strip() or discovered.name
            resolved_desc = (
                description.strip()
                if isinstance(description, str) and description.strip()
                else discovered.description
            )
            updated = repo.update_source(
                strategy,
                name=resolved_name,
                description=resolved_desc,
                class_name=discovered.class_name,
                config_class=discovered.config_class,
                default_config=discovered.default_config,
                config_schema=discovered.config_schema,
                requires_market_data=discovered.requires_market_data,
                source_code=source_code,
                allow_source_view=allow_source_view,
            )
            return StrategyRepository.to_api_dict(updated)

        return await run_db(self._session_factory, _update)

    async def register_strategy_from_file(self, filename: str) -> dict[str, Any]:
        from shared.artifacts import ArtifactLocation

        try:
            location = ArtifactLocation.local_strategies(filename)
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
        return await self.register_strategy_from_location(location)

    @audited("strategy.register", "strategy")
    async def register_strategy_from_location(self, location) -> dict[str, Any]:
        """
        Register a strategy from ``source_url`` + ``source_path``.

        - ADMIN → global SYSTEM strategy (created_by_user_id=NULL, is_global=True)
        - USER  → owned by this user (is_global=False)

        Artifact is materialized (local open / S3 / GCS download) for discovery.
        """
        from app.db.models.user import UserRole
        from app.services.strategy_discovery import discover_strategy_from_location
        from shared.artifacts import ArtifactLocation

        if not isinstance(location, ArtifactLocation):
            location = ArtifactLocation.from_parts(
                location.source_url,
                location.source_path,
            )

        try:
            discovered = await asyncio.to_thread(
                discover_strategy_from_location, location
            )
        except FileNotFoundError as exc:
            raise NotFoundError(str(exc)) from exc
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc

        as_system = self._user_role == UserRole.ADMIN

        def _persist_strategy(db: Session) -> dict[str, Any]:
            strategies = StrategyRepository(db)
            if strategies.get_by_slug(discovered.slug) is not None:
                raise ConflictError(
                    f"Strategy slug '{discovered.slug}' already registered.",
                )

            strategy = strategies.create(
                slug=discovered.slug,
                name=discovered.name,
                description=discovered.description,
                module=discovered.module,
                class_name=discovered.class_name,
                config_class=discovered.config_class,
                default_config=discovered.default_config,
                config_schema=discovered.config_schema,
                requires_market_data=discovered.requires_market_data,
                created_by_user_id=None if as_system else self._user_pk,
                is_global=as_system,
                source_url=discovered.source_url,
                source_path=discovered.source_path,
            )
            return StrategyRepository.to_api_dict(strategy)

        result = await run_db(self._session_factory, _persist_strategy)

        logger.info(
            "Registered strategy slug=%s uri=%s as %s by user=%s",
            discovered.slug,
            discovered.source_uri,
            "SYSTEM" if as_system else self._user_id,
            self._user_id,
        )
        return result

    @audited("strategy.grant_access", "strategy")
    async def grant_strategy_access(self, slug: str, username: str) -> dict[str, Any]:
        def _grant(db: Session) -> dict[str, Any]:
            strategies = StrategyRepository(db)
            strategy = strategies.get_by_slug(slug)
            if strategy is None:
                raise NotFoundError(f"Unknown strategy '{slug}'.")
            if strategy.is_global:
                raise BadRequestError(
                    "Global strategies are already available to all users."
                )
            if strategy.created_by_user_id != self._user_pk:
                raise ForbiddenError("Only the strategy owner can grant access.")

            target = UserRepository(db).get_by_username(username)
            if target is None:
                raise NotFoundError(f"User '{username}' not found.")
            if target.id == self._user_pk:
                raise BadRequestError("Owner already has access.")

            already_granted = (
                strategies.get_accessible_by_slug(target.id, slug) is not None
            )
            strategies.grant_access(
                strategy=strategy,
                user_id=target.id,
                granted_by_user_id=self._user_pk,
            )
            result = {
                "slug": strategy.slug,
                "granted_to": target.username,
                "granted_by": self._user_id,
            }
            return UnchangedAuditResult(result) if already_granted else result

        return await run_db(self._session_factory, _grant)
