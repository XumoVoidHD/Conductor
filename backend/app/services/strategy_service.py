"""Strategy Vault registration, listing, and access-grant business logic."""
from __future__ import annotations

import asyncio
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
    ) -> dict[str, Any]:
        from shared.artifacts import ArtifactLocation

        try:
            if filename:
                location = ArtifactLocation.local_strategies(filename)
            elif source_url and source_path:
                location = ArtifactLocation.from_parts(source_url, source_path)
            else:
                raise BadRequestError(
                    "Provide either filename or both source_url and source_path.",
                )
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
        return await self.register_strategy_from_location(location)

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
