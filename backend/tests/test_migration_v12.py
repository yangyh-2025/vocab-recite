"""Schema v12 migration tests.

Asserts:
* 4 new columns added to ``agent_daily_runs``.
* 3 new columns added to ``users``.
* ``lookup_history`` and ``user_study_events_archive`` tables created.
* ``lookup_history`` enforces UNIQUE(user_id, phrase).
* ``init_db()`` is idempotent — running it twice leaves version=12 and
  row counts unchanged.
"""
from __future__ import annotations

import aiosqlite
import pytest

from .conftest import run_async


_NEW_AGENT_RUN_COLUMNS = (
    "cost_credits",
    "rationale",
    "generator_version",
    "user_tier",
)

_NEW_USER_COLUMNS = (
    "agent_topic_whitelist",
    "agent_topic_temp_blacklist",
    "agent_pause_until",
)


async def _table_exists(db: aiosqlite.Connection, name: str) -> bool:
    async with db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ) as cur:
        return (await cur.fetchone()) is not None


async def _column_exists(
    db: aiosqlite.Connection, table: str, column: str
) -> bool:
    async with db.execute(f"PRAGMA table_info({table})") as cur:
        rows = await cur.fetchall()
    return any(row[1] == column for row in rows)


def test_v12_adds_four_columns_to_agent_daily_runs(initialized_db):
    async def _check():
        async with aiosqlite.connect(initialized_db) as db:
            for col in _NEW_AGENT_RUN_COLUMNS:
                assert await _column_exists(
                    db, "agent_daily_runs", col
                ), f"missing column agent_daily_runs.{col}"

    run_async(_check())


def test_v12_adds_three_columns_to_users(initialized_db):
    async def _check():
        async with aiosqlite.connect(initialized_db) as db:
            for col in _NEW_USER_COLUMNS:
                assert await _column_exists(
                    db, "users", col
                ), f"missing column users.{col}"

    run_async(_check())


def test_v12_creates_lookup_history_and_archive_tables(initialized_db):
    """Both new tables exist; lookup_history enforces UNIQUE(user_id, phrase)."""

    async def _check():
        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("PRAGMA foreign_keys = ON")

            assert await _table_exists(db, "lookup_history")
            assert await _table_exists(db, "user_study_events_archive")

            # Seed a user so the FK is satisfied.
            cur = await db.execute(
                """
                INSERT INTO users (username, email, password_hash, avatar)
                VALUES ('lookup_test_user', 'lookup_test@example.com', 'x', '🐱')
                """,
            )
            user_id = cur.lastrowid
            await db.commit()

            await db.execute(
                "INSERT INTO lookup_history (user_id, phrase, source) "
                "VALUES (?, ?, ?)",
                (user_id, "ephemeral", "manual"),
            )
            await db.commit()

            # Second insert with same (user_id, phrase) must trip the UNIQUE.
            with pytest.raises(aiosqlite.IntegrityError):
                await db.execute(
                    "INSERT INTO lookup_history (user_id, phrase, source) "
                    "VALUES (?, ?, ?)",
                    (user_id, "ephemeral", "article"),
                )
                await db.commit()

    run_async(_check())


def test_v12_idempotent(initialized_db):
    """Running init_db() a second time should be a no-op (no errors, no row drift)."""

    async def _check():
        from database import CURRENT_SCHEMA_VERSION, init_db

        # Snapshot row counts on the new tables before re-running.
        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT COUNT(*) AS c FROM lookup_history"
            ) as cur:
                lookup_before = (await cur.fetchone())["c"]
            async with db.execute(
                "SELECT COUNT(*) AS c FROM user_study_events_archive"
            ) as cur:
                archive_before = (await cur.fetchone())["c"]

        await init_db()  # second call

        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT MAX(version) AS v FROM schema_version"
            ) as cur:
                row = await cur.fetchone()
            assert row["v"] == 12 == CURRENT_SCHEMA_VERSION

            assert await _table_exists(db, "lookup_history")
            assert await _table_exists(db, "user_study_events_archive")
            for col in _NEW_AGENT_RUN_COLUMNS:
                assert await _column_exists(db, "agent_daily_runs", col)
            for col in _NEW_USER_COLUMNS:
                assert await _column_exists(db, "users", col)

            async with db.execute(
                "SELECT COUNT(*) AS c FROM lookup_history"
            ) as cur:
                lookup_after = (await cur.fetchone())["c"]
            async with db.execute(
                "SELECT COUNT(*) AS c FROM user_study_events_archive"
            ) as cur:
                archive_after = (await cur.fetchone())["c"]

            assert lookup_after == lookup_before
            assert archive_after == archive_before

    run_async(_check())
