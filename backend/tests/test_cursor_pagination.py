"""Unit and integration tests for cursor (keyset) pagination on audit and backtests."""
from __future__ import annotations

import uuid
from datetime import datetime
from datetime import timedelta
from datetime import timezone

import pytest

from app.core.errors import BadRequestError
from app.core.pagination import decode_cursor
from app.core.pagination import encode_cursor
from app.core.pagination import validate_pagination_params
from app.core.security import create_access_token
from app.core.security import hash_password
from app.db.models.audit_event import AuditEvent
from app.db.models.backtest_job import BacktestJob
from app.db.models.user import User
from app.db.models.user import UserRole


# ---------------------------------------------------------------------------
# Pure unit tests for cursor encoding / decoding / validation
# ---------------------------------------------------------------------------


def test_cursor_round_trip_utc_and_naive():
    item_id = uuid.uuid4()
    ts_utc = datetime(2026, 6, 15, 12, 30, 45, 123456, tzinfo=timezone.utc)
    token = encode_cursor(ts_utc, item_id)
    decoded_ts, decoded_id = decode_cursor(token)
    assert decoded_ts == ts_utc
    assert decoded_id == item_id

    ts_naive = datetime(2026, 6, 15, 12, 30, 45, 123456)
    decoded_naive_ts, decoded_naive_id = decode_cursor(encode_cursor(ts_naive, item_id))
    assert decoded_naive_ts == ts_utc
    assert decoded_naive_id == item_id


@pytest.mark.parametrize(
    "bad_cursor",
    [
        "",
        "   ",
        "not-valid-base64!!!",
        "e30",  # "{}"
        "W10",  # "[]"
        "eyJjIjoiMjAyNi0wMS0wMVQwMDowMDowMCswMDowMCIsImkiOiJub3QtYS11dWlkIn0",
        "eyJjIjoibm90LWEtZGF0ZSIsImkiOiIwMDAwMDAwMC0wMDAwLTQwMDAtODAwMC0wMDAwMDAwMDAwMDEifQ",
    ],
)
def test_decode_cursor_rejects_invalid_tokens(bad_cursor: str):
    with pytest.raises(BadRequestError) as exc_info:
        decode_cursor(bad_cursor)
    assert exc_info.value.code == "invalid_cursor"


def test_validate_pagination_params_rejects_cursor_and_offset():
    token = encode_cursor(datetime(2026, 1, 1, tzinfo=timezone.utc), uuid.uuid4())
    with pytest.raises(BadRequestError) as exc_info:
        validate_pagination_params(cursor=token, offset=0)
    assert exc_info.value.code == "invalid_pagination"

    assert validate_pagination_params(cursor=None, offset=None) is None
    assert validate_pagination_params(cursor=None, offset=10) is None
    decoded = validate_pagination_params(cursor=token, offset=None)
    assert decoded is not None


# ---------------------------------------------------------------------------
# PostgreSQL integration tests via ASGI client
# ---------------------------------------------------------------------------


def _seed_user(db, username: str, role: UserRole = UserRole.USER) -> tuple[User, dict[str, str]]:
    user = User(
        username=username,
        email=f"{username}@example.com",
        password_hash=hash_password("StrongPass123!"),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(
        str(user.id),
        extra_claims={"username": user.username, "role": user.role.value},
    )
    return user, {"Authorization": f"Bearer {token}"}


def _make_backtest(
    user_id: uuid.UUID,
    created_at: datetime,
    *,
    job_id: uuid.UUID | None = None,
) -> BacktestJob:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return BacktestJob(
        id=job_id or uuid.uuid4(),
        user_id=user_id,
        strategy_id=None,
        strategy_slug="ema_cross",
        strategy_name="EMA Cross",
        symbol="BTCUSDT.EXTERNAL",
        timeframe="1h",
        start_date=start,
        end_date=start + timedelta(days=5),
        initial_balance=10000.0,
        config={},
        status="completed",
        created_at=created_at,
    )


@pytest.mark.asyncio
async def test_backtests_cursor_pagination_ties_and_no_drift(api, db_factory):
    client, _ = api
    base_ts = datetime(2026, 5, 1, 10, 0, 0, tzinfo=timezone.utc)

    with db_factory() as db:
        alice, alice_headers = _seed_user(db, "alice_bt")
        bob, _ = _seed_user(db, "bob_bt")

        # Include tied created_at timestamps to verify deterministic (created_at DESC, id DESC) ordering.
        jobs = [
            _make_backtest(alice.id, base_ts + timedelta(minutes=1)),
            _make_backtest(alice.id, base_ts + timedelta(minutes=2)),
            _make_backtest(alice.id, base_ts + timedelta(minutes=2)),  # tie
            _make_backtest(alice.id, base_ts + timedelta(minutes=3)),
            _make_backtest(alice.id, base_ts + timedelta(minutes=4)),
            _make_backtest(bob.id, base_ts + timedelta(minutes=5)),  # other tenant
        ]
        db.add_all(jobs)
        db.commit()

    expected_ids = [
        str(j.id)
        for j in sorted(jobs[:5], key=lambda row: (row.created_at, row.id), reverse=True)
    ]

    # Walk all pages with limit=2 via cursor; insert a newer job mid-traversal to confirm no duplicate drift.
    collected: list[str] = []
    cursor: str | None = None
    page_num = 0
    while True:
        params = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        resp = await client.get("/api/v1/backtests", params=params, headers=alice_headers)
        assert resp.status_code == 200
        body = resp.json()
        collected.extend(item["id"] for item in body["backtests"])

        if page_num == 0:
            assert body["total"] == 5
            assert body["has_more"] is True
            assert body["next_cursor"] is not None
            # Insert a brand-new job with a newer timestamp while paginating.
            with db_factory() as db:
                db.add(_make_backtest(alice.id, base_ts + timedelta(minutes=10)))
                db.commit()

        page_num += 1
        if not body["has_more"]:
            assert body["next_cursor"] is None
            break
        cursor = body["next_cursor"]

    # Cursor traversal sees the exact original 5 rows with zero duplicates despite the newer insert.
    assert collected == expected_ids

    # Backwards-compatible offset pagination still works.
    off_resp = await client.get(
        "/api/v1/backtests",
        params={"limit": 2, "offset": 2},
        headers=alice_headers,
    )
    assert off_resp.status_code == 200
    off_body = off_resp.json()
    assert off_body["offset"] == 2
    assert len(off_body["backtests"]) == 2
    assert off_body["has_more"] is True
    assert off_body["next_cursor"] is not None

    # Error cases: malformed cursor and cursor+offset together.
    bad_cursor = await client.get(
        "/api/v1/backtests",
        params={"cursor": "bad-token"},
        headers=alice_headers,
    )
    assert bad_cursor.status_code == 400
    assert bad_cursor.json()["code"] == "invalid_cursor"

    both = await client.get(
        "/api/v1/backtests",
        params={"cursor": off_body["next_cursor"], "offset": 0},
        headers=alice_headers,
    )
    assert both.status_code == 400
    assert both.json()["code"] == "invalid_pagination"


@pytest.mark.asyncio
async def test_audit_cursor_pagination_ties_and_append(api, db_factory):
    client, _ = api
    base_ts = datetime(2026, 5, 2, 10, 0, 0, tzinfo=timezone.utc)

    with db_factory() as db:
        alice, alice_headers = _seed_user(db, "alice_audit")
        bob, _ = _seed_user(db, "bob_audit")

        events = [
            AuditEvent(
                id=uuid.uuid4(),
                user_id=alice.id,
                action="node.deploy",
                resource_type="node",
                resource_id=f"node-{idx}",
                outcome="success",
                request_id=f"req-{idx}",
                created_at=base_ts + timedelta(seconds=ts_offset),
            )
            for idx, ts_offset in enumerate([1, 2, 2, 3, 4])
        ]
        events.append(
            AuditEvent(
                id=uuid.uuid4(),
                user_id=bob.id,
                action="node.deploy",
                resource_type="node",
                resource_id="bob-node",
                outcome="success",
                request_id="req-bob",
                created_at=base_ts + timedelta(seconds=1),
            )
        )
        db.add_all(events)
        db.commit()

    expected_ids = [
        str(ev.id) for ev in sorted(events[:5], key=lambda row: (row.created_at, row.id))
    ]

    collected: list[str] = []
    cursor: str | None = None
    while True:
        params = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        resp = await client.get("/api/v1/audit", params=params, headers=alice_headers)
        assert resp.status_code == 200
        body = resp.json()
        collected.extend(item["id"] for item in body["items"])
        if not body["has_more"]:
            assert body["next_cursor"] is None
            break
        assert body["next_cursor"] is not None
        cursor = body["next_cursor"]

    assert collected == expected_ids

    # Invalid cursor & mutually exclusive params.
    bad = await client.get("/api/v1/audit", params={"cursor": "!!!"}, headers=alice_headers)
    assert bad.status_code == 400
    assert bad.json()["code"] == "invalid_cursor"

    both = await client.get(
        "/api/v1/audit",
        params={"cursor": encode_cursor(base_ts, uuid.uuid4()), "offset": 0},
        headers=alice_headers,
    )
    assert both.status_code == 400
    assert both.json()["code"] == "invalid_pagination"
