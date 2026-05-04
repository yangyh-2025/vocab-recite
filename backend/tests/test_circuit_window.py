"""Tests for the BudgetGuard circuit-breaker rolling-window change.

Wave-3 flips the failure window from 24h to 7d (168h) while keeping the
threshold (7 fails) and the block duration (24h) unchanged.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import aiosqlite

from .conftest import run_async


def _now_utc_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


async def _create_user(db_path: str, username: str) -> int:
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO users (username, email, password_hash, avatar)
            VALUES (?, ?, 'x', '🐱')
            """,
            (username, f"{username}@example.com"),
        )
        await db.commit()
        return cur.lastrowid


async def _seed_circuit(
    db_path: str,
    user_id: int,
    fail_count: int,
    last_fail_at: datetime,
    blocked_until: datetime | None = None,
) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "INSERT OR IGNORE INTO agent_user_circuit (user_id) VALUES (?)",
            (user_id,),
        )
        await db.execute(
            """
            UPDATE agent_user_circuit
               SET fail_count = ?,
                   last_fail_at = ?,
                   blocked_until = ?
             WHERE user_id = ?
            """,
            (
                fail_count,
                _fmt(last_fail_at),
                _fmt(blocked_until) if blocked_until is not None else None,
                user_id,
            ),
        )
        await db.commit()


def test_circuit_window_constant_is_168():
    from services.agent.guards import budget as budget_guard

    assert budget_guard._CIRCUIT_FAIL_WINDOW_HOURS == 168
    # The threshold and block duration must be unchanged.
    assert budget_guard._CIRCUIT_FAIL_THRESHOLD == 7
    assert budget_guard._CIRCUIT_BLOCK_HOURS == 24


def test_circuit_blocks_after_7_failures_in_7d(initialized_db):
    """A user with 7 failures and a still-active block must be denied;
    once the block expires AND the last failure falls outside the 7-day
    window, preflight allows the user through again."""

    async def _check():
        from services.agent.guards import budget as budget_guard

        user_id = await _create_user(initialized_db, "circuit_blocked")
        now = _now_utc_naive()

        # Branch 1: 7 failures within the last 6 days, blocked_until is in
        # the future ⇒ preflight must REFUSE with circuit_open.
        await _seed_circuit(
            initialized_db,
            user_id=user_id,
            fail_count=7,
            last_fail_at=now - timedelta(days=6),
            blocked_until=now + timedelta(hours=12),
        )
        verdict = await budget_guard.preflight(user_id, now.date().isoformat())
        assert verdict.allow is False
        assert verdict.block_reason == "circuit_open"

        # Branch 2: window has expired (last failure 8 days ago) AND the
        # 24h block has long since ended ⇒ preflight must ALLOW.
        await _seed_circuit(
            initialized_db,
            user_id=user_id,
            fail_count=7,
            last_fail_at=now - timedelta(days=8),
            blocked_until=now - timedelta(hours=1),  # expired
        )
        verdict = await budget_guard.preflight(user_id, now.date().isoformat())
        assert verdict.allow is True
        assert verdict.block_reason is None

    run_async(_check())
