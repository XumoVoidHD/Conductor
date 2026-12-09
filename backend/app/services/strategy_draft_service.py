"""Per-user private strategy draft workspace service (no AI yet)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import SessionLocal, run_db
from app.core.errors import BadRequestError, NotFoundError
from app.db.models.strategy import Strategy
from app.db.models.strategy_draft import StrategyDraft
from app.db.models.user import User, UserRole
from app.services.strategy_service import StrategyService
from app.services.strategy_validator import validate_strategy_source

DEFAULT_STARTER_STRATEGY = '''"""Custom EMA Crossover starter strategy."""
from __future__ import annotations

from decimal import Decimal

import pandas as pd

from nautilus_trader.config import PositiveInt
from nautilus_trader.config import StrategyConfig
from nautilus_trader.core.correctness import PyCondition
from nautilus_trader.indicators import ExponentialMovingAverage
from nautilus_trader.model.data import Bar
from nautilus_trader.model.data import BarType
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.enums import TimeInForce
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.trading.strategy import Strategy


class CustomEmaConfig(StrategyConfig, frozen=True):
    """Configuration for ``CustomEmaStrategy``."""

    instrument_id: InstrumentId
    bar_type: BarType
    trade_size: Decimal = Decimal("0.01")
    fast_ema_period: PositiveInt = 10
    slow_ema_period: PositiveInt = 20
    request_historical_bars: bool = False
    close_positions_on_stop: bool = True


class CustomEmaStrategy(Strategy):
    """Long-only EMA crossover starter template."""

    def __init__(self, config: CustomEmaConfig) -> None:
        PyCondition.is_true(
            config.fast_ema_period < config.slow_ema_period,
            f"{config.fast_ema_period=} must be less than {config.slow_ema_period=}",
        )
        super().__init__(config)
        self._instrument: Instrument | None = None
        self.fast_ema = ExponentialMovingAverage(config.fast_ema_period)
        self.slow_ema = ExponentialMovingAverage(config.slow_ema_period)

    def on_start(self) -> None:
        self._instrument = self.cache.instrument(self.config.instrument_id)
        if self._instrument is None:
            self.log.error(f"Instrument not in cache: {self.config.instrument_id}")
            self.stop()
            return
        self.register_indicator_for_bars(self.config.bar_type, self.fast_ema)
        self.register_indicator_for_bars(self.config.bar_type, self.slow_ema)
        if self.config.request_historical_bars:
            self.request_bars(
                self.config.bar_type,
                start=self._clock.utc_now() - pd.Timedelta(days=1),
            )
        self.subscribe_bars(self.config.bar_type)

    def on_bar(self, bar: Bar) -> None:
        if not self.indicators_initialized() or bar.is_single_price():
            return
        if self.fast_ema.value >= self.slow_ema.value:
            if self.portfolio.is_flat(self.config.instrument_id):
                order = self.order_factory.market(
                    instrument_id=self.config.instrument_id,
                    order_side=OrderSide.BUY,
                    quantity=self._instrument.make_qty(self.config.trade_size),
                    time_in_force=TimeInForce.GTC,
                )
                self.submit_order(order)
        elif not self.portfolio.is_flat(self.config.instrument_id):
            self.close_all_positions(self.config.instrument_id)

    def on_stop(self) -> None:
        self.unsubscribe_bars(self.config.bar_type)
        if self.config.close_positions_on_stop:
            self.close_all_positions(self.config.instrument_id)
'''


def _serialize_draft(
    row: StrategyDraft,
    published_slug: str | None = None,
    *,
    include_validation: bool = False,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": str(row.id),
        "name": row.name,
        "slug": row.slug,
        "source_code": row.source_code,
        "messages": list(row.messages or []),
        "published_strategy_id": str(row.published_strategy_id) if row.published_strategy_id else None,
        "published_strategy_slug": published_slug,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }
    if include_validation:
        res = validate_strategy_source(row.source_code, row.slug or "custom_strategy")
        discovered = res.discovered
        payload["validation"] = {
            "valid": res.valid,
            "errors": [issue.to_dict() for issue in res.errors],
            "name": discovered.name if discovered else None,
            "description": discovered.description if discovered else None,
            "class_name": discovered.class_name if discovered else None,
            "config_class": discovered.config_class if discovered else None,
            "default_config": discovered.default_config if discovered else {},
            "config_schema": discovered.config_schema if discovered else None,
            "requires_market_data": discovered.requires_market_data if discovered else False,
        }
    return payload


class StrategyDraftService:
    """Tenant-scoped draft CRUD + stub chat log."""

    def __init__(
        self,
        user: User,
        *,
        session_factory: sessionmaker[Session] = SessionLocal,
        redis_client: aioredis.Redis | None = None,
    ) -> None:
        self._user = user
        self._user_pk = user.id
        self._user_role = user.role
        self._session_factory = session_factory
        self._redis = redis_client

    def _get_owned(self, db: Session, draft_id: uuid.UUID) -> tuple[StrategyDraft, str | None]:
        row = db.scalar(
            select(StrategyDraft).where(
                StrategyDraft.id == draft_id,
                StrategyDraft.user_id == self._user_pk,
            )
        )
        if row is None:
            raise NotFoundError(f"Strategy draft '{draft_id}' not found.")
        slug = None
        if row.published_strategy_id is not None:
            pub = db.get(Strategy, row.published_strategy_id)
            slug = pub.slug if pub is not None else None
        return row, slug

    async def list_drafts(self) -> dict[str, Any]:
        def _load(db: Session) -> list[dict[str, Any]]:
            rows = list(
                db.scalars(
                    select(StrategyDraft)
                    .where(StrategyDraft.user_id == self._user_pk)
                    .order_by(StrategyDraft.updated_at.desc(), StrategyDraft.id)
                )
            )
            pub_ids = [r.published_strategy_id for r in rows if r.published_strategy_id]
            slug_map: dict[uuid.UUID, str] = {}
            if pub_ids:
                for strat in db.scalars(select(Strategy).where(Strategy.id.in_(pub_ids))):
                    slug_map[strat.id] = strat.slug
            return [
                _serialize_draft(
                    r,
                    slug_map.get(r.published_strategy_id) if r.published_strategy_id else None,
                )
                for r in rows
            ]

        items = await run_db(self._session_factory, _load)
        return {"items": items, "total": len(items)}

    async def create_draft(
        self,
        *,
        name: str | None = None,
        slug: str | None = None,
        source_code: str | None = None,
    ) -> dict[str, Any]:
        def _create(db: Session) -> dict[str, Any]:
            clean_name = (name or "").strip() or "Untitled Strategy"
            clean_slug = (slug or "").strip() or None
            code = source_code if source_code is not None else DEFAULT_STARTER_STRATEGY
            row = StrategyDraft(
                user_id=self._user_pk,
                name=clean_name,
                slug=clean_slug,
                source_code=code,
                messages=[],
            )
            db.add(row)
            db.commit()
            db.refresh(row)
            return _serialize_draft(row, include_validation=True)

        return await run_db(self._session_factory, _create)

    async def get_draft(self, draft_id: uuid.UUID) -> dict[str, Any]:
        def _load(db: Session) -> dict[str, Any]:
            row, slug = self._get_owned(db, draft_id)
            return _serialize_draft(row, slug, include_validation=True)

        return await run_db(self._session_factory, _load)

    async def update_draft(
        self,
        draft_id: uuid.UUID,
        *,
        name: str | None = None,
        slug: str | None = None,
        source_code: str | None = None,
    ) -> dict[str, Any]:
        def _update(db: Session) -> dict[str, Any]:
            row, pub_slug = self._get_owned(db, draft_id)
            if name is not None:
                cleaned = name.strip()
                if not cleaned:
                    raise BadRequestError("Draft name must not be blank.")
                row.name = cleaned
            if slug is not None:
                row.slug = slug.strip() or None
            if source_code is not None:
                row.source_code = source_code
            row.updated_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(row)
            return _serialize_draft(row, pub_slug, include_validation=True)

        return await run_db(self._session_factory, _update)

    async def delete_draft(self, draft_id: uuid.UUID) -> None:
        def _delete(db: Session) -> None:
            row, _ = self._get_owned(db, draft_id)
            db.delete(row)
            db.commit()

        await run_db(self._session_factory, _delete)

    async def append_message(
        self,
        draft_id: uuid.UUID,
        content: str,
    ) -> dict[str, Any]:
        trimmed = content.strip()
        if not trimmed:
            raise BadRequestError("Message content must not be empty.")

        def _append(db: Session) -> dict[str, Any]:
            row, pub_slug = self._get_owned(db, draft_id)
            now = datetime.now(timezone.utc).isoformat()
            # shortcut: static chat stub, replace with LLM tool loop in AI phase
            next_messages = [
                *list(row.messages or []),
                {
                    "id": str(uuid.uuid4()),
                    "role": "user",
                    "content": trimmed,
                    "created_at": now,
                },
                {
                    "id": str(uuid.uuid4()),
                    "role": "assistant",
                    "content": (
                        "AI strategy assistant is not connected yet. Your message has been "
                        "saved to this draft—use the Code Editor, Validate, Backtest, and Publish controls on the right."
                    ),
                    "created_at": now,
                },
            ]
            row.messages = next_messages
            row.updated_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(row)
            return _serialize_draft(row, pub_slug)

        return await run_db(self._session_factory, _append)

    async def publish_draft(
        self,
        draft_id: uuid.UUID,
        *,
        slug: str | None = None,
        name: str | None = None,
        description: str | None = None,
        is_public: bool | None = None,
        allow_source_view: bool | None = None,
    ) -> dict[str, Any]:
        def _inspect(db: Session) -> tuple[str, str | None, str, dict[str, Any] | None]:
            row, _ = self._get_owned(db, draft_id)
            pub_info = None
            if row.published_strategy_id is not None:
                pub = db.get(Strategy, row.published_strategy_id)
                if pub is not None:
                    is_owner = pub.created_by_user_id == self._user_pk
                    is_admin = self._user_role == UserRole.ADMIN
                    pub_info = {
                        "id": pub.id,
                        "slug": pub.slug,
                        "is_global": pub.is_global,
                        "is_readonly": bool(pub.is_readonly),
                        "can_edit": (not pub.is_readonly)
                        and pub.source_url == "db://strategies"
                        and (is_owner or (pub.is_global and is_admin)),
                    }
            return row.source_code, row.slug, row.name, pub_info

        source_code, draft_slug, draft_name, pub_info = await run_db(
            self._session_factory, _inspect
        )
        strategy_svc = StrategyService(
            self._user,
            session_factory=self._session_factory,
            redis_client=self._redis,
        )
        requested_slug = (slug or draft_slug or draft_name).strip()
        resolved_name = (name or draft_name).strip() or None

        can_update_existing = (
            pub_info is not None
            and pub_info["can_edit"]
            and (is_public is None or bool(is_public) == bool(pub_info["is_global"]))
            and (
                not slug
                or slug.strip() == pub_info["slug"]
                or StrategyService._normalize_custom_slug(
                    slug,
                    user_pk=self._user_pk,
                    is_global=bool(pub_info["is_global"]),
                )
                == pub_info["slug"]
            )
        )

        if can_update_existing:
            published = await strategy_svc.update_strategy_source(
                pub_info["slug"],
                source_code=source_code,
                name=resolved_name,
                description=description,
                allow_source_view=allow_source_view,
            )
        else:
            published = await strategy_svc.register_strategy_from_source(
                source_code=source_code,
                slug=requested_slug,
                name=resolved_name,
                description=description,
                is_public=is_public,
                allow_source_view=bool(allow_source_view),
            )

        def _link_published(db: Session) -> None:
            row, _ = self._get_owned(db, draft_id)
            strat = db.scalar(select(Strategy).where(Strategy.slug == published["slug"]))
            if strat is not None:
                row.published_strategy_id = strat.id
                row.slug = strat.slug
                row.updated_at = datetime.now(timezone.utc)
                db.commit()

        await run_db(self._session_factory, _link_published)
        return published
