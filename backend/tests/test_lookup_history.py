"""Tests for Worker-6 changes (lookup_history, profiler lookups, lapsed signal).

Cases:
1. ``test_lookup_writes_history_row`` — first lookup creates a count=1 row.
2. ``test_lookup_increments_count_on_repeat`` — second lookup bumps count and
   updates last_at.
3. ``test_top_lookups_returns_recent_first`` — helper returns phrases ordered
   by ``last_at DESC``.
4. ``test_lapsed_user_signal_999_when_no_runs`` — fresh user → 999.
5. ``test_lapsed_user_signal_real_days`` — agent_daily_runs(complete) 5d ago
   → days_since_last_complete ≈ 5 (±1).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import aiosqlite

from .conftest import run_async


async def _create_user(db_path: str, username: str = "lookup_user") -> int:
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            "INSERT INTO users (username, email, password_hash, avatar) "
            "VALUES (?, ?, 'x', '🐱')",
            (username, f"{username}@example.com"),
        )
        await db.commit()
        return cur.lastrowid


def test_lookup_writes_history_row(initialized_db):
    async def _check():
        from routers.lookup import _record_lookup_history

        user_id = await _create_user(initialized_db, "lh_writer")
        await _record_lookup_history(user_id, "ephemeral", "article")

        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT phrase, lookup_count, source FROM lookup_history "
                "WHERE user_id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
        assert row is not None, "lookup_history row not created"
        assert row["phrase"] == "ephemeral"
        assert int(row["lookup_count"]) == 1
        assert row["source"] == "article"

    run_async(_check())


def test_lookup_increments_count_on_repeat(initialized_db):
    async def _check():
        from routers.lookup import _record_lookup_history

        user_id = await _create_user(initialized_db, "lh_repeat")
        await _record_lookup_history(user_id, "fleeting", "article")

        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT last_at FROM lookup_history "
                "WHERE user_id = ? AND phrase = ?",
                (user_id, "fleeting"),
            ) as cur:
                first_row = await cur.fetchone()
        first_last_at = first_row["last_at"]

        # Bump the existing first_at backward so we can prove last_at moved.
        async with aiosqlite.connect(initialized_db) as db:
            await db.execute(
                "UPDATE lookup_history SET last_at = ? "
                "WHERE user_id = ? AND phrase = ?",
                ("2000-01-01 00:00:00", user_id, "fleeting"),
            )
            await db.commit()

        await _record_lookup_history(user_id, "fleeting", None)

        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT lookup_count, last_at, source FROM lookup_history "
                "WHERE user_id = ? AND phrase = ?",
                (user_id, "fleeting"),
            ) as cur:
                row = await cur.fetchone()
        assert int(row["lookup_count"]) == 2
        assert row["last_at"] != "2000-01-01 00:00:00"
        # source should preserve the first non-null value via COALESCE.
        assert row["source"] == "article"
        assert first_last_at  # smoke check

    run_async(_check())


def test_top_lookups_returns_recent_first(initialized_db):
    async def _check():
        from services.agent.profiler_personality import _top_lookups

        user_id = await _create_user(initialized_db, "lh_recent")

        # Insert 3 rows with explicit last_at values so order is unambiguous.
        async with aiosqlite.connect(initialized_db) as db:
            await db.execute(
                "INSERT INTO lookup_history (user_id, phrase, source, "
                "last_at, first_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, "oldest", "article",
                 "2024-01-01 00:00:00", "2024-01-01 00:00:00"),
            )
            await db.execute(
                "INSERT INTO lookup_history (user_id, phrase, source, "
                "last_at, first_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, "middle", "article",
                 "2024-06-01 00:00:00", "2024-06-01 00:00:00"),
            )
            await db.execute(
                "INSERT INTO lookup_history (user_id, phrase, source, "
                "last_at, first_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, "newest", "article",
                 "2025-01-01 00:00:00", "2025-01-01 00:00:00"),
            )
            await db.commit()

        phrases = await _top_lookups(user_id, limit=5)
        assert phrases == ["newest", "middle", "oldest"], phrases

    run_async(_check())


def test_lapsed_user_signal_999_when_no_runs(initialized_db):
    async def _check():
        from services.agent.events_aggregator import aggregate

        user_id = await _create_user(initialized_db, "lapsed_fresh")
        snapshot = await aggregate(user_id)
        assert snapshot.days_since_last_complete == 999

    run_async(_check())


def test_lapsed_user_signal_real_days(initialized_db):
    async def _check():
        from services.agent.events_aggregator import aggregate

        user_id = await _create_user(initialized_db, "lapsed_real")

        five_days_ago = (
            datetime.now(timezone.utc) - timedelta(days=5)
        ).strftime("%Y-%m-%d %H:%M:%S")
        plan_date_5d = (
            datetime.now(timezone.utc) - timedelta(days=5)
        ).strftime("%Y-%m-%d")

        async with aiosqlite.connect(initialized_db) as db:
            await db.execute(
                "INSERT INTO agent_daily_runs "
                "(user_id, plan_date, status, priority, complete_at) "
                "VALUES (?, ?, 'complete', 'cron', ?)",
                (user_id, plan_date_5d, five_days_ago),
            )
            await db.commit()

        snapshot = await aggregate(user_id)
        # Allow ±1 day for clock-edge behaviour around midnight.
        assert 4 <= snapshot.days_since_last_complete <= 6, (
            f"expected ~5 days, got {snapshot.days_since_last_complete}"
        )

    run_async(_check())
