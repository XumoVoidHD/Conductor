"""User-scoped preset CRUD using the same strategy access rules as deployment."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import run_db
from app.core.deps import get_current_user, get_session_factory
from app.core.errors import ConflictError, NotFoundError
from app.db.models.strategy_preset import StrategyPreset
from app.db.models.user import User
from app.repositories.strategy_repository import StrategyRepository
from app.services.strategy_config import validate_strategy_config

router = APIRouter(prefix="/strategy-presets", tags=["strategy presets"])


class PresetInput(BaseModel):
    strategy_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    config: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Name must not be blank")
        return value.strip()


def serialize(row, slug):
    return {
        "id": str(row.id),
        "strategy_id": slug,
        "name": row.name,
        "config": row.config,
        "created_at": row.created_at.isoformat(),
    }


@router.get("")
async def list_presets(
    limit: int = Query(200, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    factory: sessionmaker[Session] = Depends(get_session_factory),
):
    def load(db):
        accessible = {
            s.id: s.slug
            for s in StrategyRepository(db).list_accessible_for_user(user.id)
        }
        rows = list(
            db.scalars(
                select(StrategyPreset)
                .where(
                    StrategyPreset.user_id == user.id,
                    StrategyPreset.strategy_id.in_(accessible),
                )
                .order_by(StrategyPreset.created_at, StrategyPreset.id)
            )
        )
        return {
            "items": [
                serialize(r, accessible[r.strategy_id])
                for r in rows[offset : offset + limit]
            ],
            "has_more": offset + limit < len(rows),
        }

    return await run_db(factory, load)


async def save(payload, preset_id, user, factory):
    def write(db):
        row = None
        if preset_id:
            row = db.scalar(
                select(StrategyPreset).where(
                    StrategyPreset.id == preset_id, StrategyPreset.user_id == user.id
                )
            )
            if row is None:
                raise NotFoundError("Preset not found.")
        strategy = StrategyRepository(db).get_accessible_by_slug(
            user.id, payload.strategy_id
        )
        if strategy is None:
            raise NotFoundError("Strategy not found.")
        config = {**(strategy.default_config or {}), **payload.config}
        validate_strategy_config(
            strategy.slug,
            config,
            requires_market_data=strategy.requires_market_data,
            defaults=strategy.default_config,
        )
        if row is None:
            row = StrategyPreset(user_id=user.id)
        row.strategy_id, row.name, row.config = strategy.id, payload.name, config
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise ConflictError(
                "A preset with this name already exists for this strategy."
            ) from None
        db.refresh(row)
        return serialize(row, strategy.slug)

    return await run_db(factory, write)


@router.post("", status_code=201)
async def create_preset(
    payload: PresetInput,
    user: User = Depends(get_current_user),
    factory: sessionmaker[Session] = Depends(get_session_factory),
):
    return await save(payload, None, user, factory)


@router.put("/{preset_id}")
async def update_preset(
    preset_id: uuid.UUID,
    payload: PresetInput,
    user: User = Depends(get_current_user),
    factory: sessionmaker[Session] = Depends(get_session_factory),
):
    return await save(payload, preset_id, user, factory)


@router.delete("/{preset_id}", status_code=204)
async def delete_preset(
    preset_id: uuid.UUID,
    user: User = Depends(get_current_user),
    factory: sessionmaker[Session] = Depends(get_session_factory),
):
    def delete(db):
        row = db.scalar(
            select(StrategyPreset).where(
                StrategyPreset.id == preset_id, StrategyPreset.user_id == user.id
            )
        )
        if row is None:
            raise NotFoundError("Preset not found.")
        db.delete(row)
        db.commit()

    await run_db(factory, delete)
    return Response(status_code=204)
