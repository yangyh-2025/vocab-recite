"""Schema v11 migration tests.

Asserts:
* All 7 new tables created.
* The 3 ALTER columns exist.
* ``point_ledger.source`` accepts ``'agent'`` (no IntegrityError on insert).
* ``init_db()`` is idempotent — running it twice leaves version=11 and no errors.
"""
from __future__ import annotations

import asyncio

import aiosqlite
import pytest

from .conftest import run_async


_NEW_TABLES = (
    "agent_daily_runs",
    "daily_agent_articles",
    "agent_daily_words",
    "agent_daily_budget",
    "agent_user_budget",
    "agent_user_circuit",
    "user_study_events",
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


def test_v11_creates_seven_tables(initialized_db):
    async def _check():
        async with aiosqlite.connect(initialized_db) as db:
            for tbl in _NEW_TABLES:
                assert await _table_exists(db, tbl), f"missing table: {tbl}"

    run_async(_check())


def test_v11_adds_three_columns(initialized_db):
    async def _check():
        async with aiosqlite.connect(initialized_db) as db:
            assert await _column_exists(db, "users", "agent_topic_blacklist")
            assert await _column_exists(db, "users", "agent_prefer_level")
            assert await _column_exists(
                db, "user_daily_stats", "agent_article_read"
            )

    run_async(_check())


def test_point_ledger_accepts_agent_source(initialized_db):
    """Inserting source='agent' must NOT raise IntegrityError."""

    async def _check():
        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("PRAGMA foreign_keys = ON")
            cur = await db.execute(
                """
                INSERT INTO users (username, email, password_hash, avatar)
                VALUES ('agent_test_user', 'agent_test@example.com', 'x', '🐱')
                """,
            )
            user_id = cur.lastrowid
            await db.commit()

            # Insert a 'agent' source row — this is the gate.
            await db.execute(
                "INSERT INTO point_ledger (user_id, points, source, ref_id) "
                "VALUES (?, ?, ?, ?)",
                (user_id, 100, "agent", "test-ref-1"),
            )
            await db.commit()

            async with db.execute(
                "SELECT source, points FROM point_ledger WHERE user_id=?",
                (user_id,),
            ) as cur2:
                row = await cur2.fetchone()
            assert row is not None
            assert row["source"] == "agent"
            assert row["points"] == 100

            # And: a bogus source still fails. Confirms CHECK is intact.
            with pytest.raises(aiosqlite.IntegrityError):
                await db.execute(
                    "INSERT INTO point_ledger (user_id, points, source) "
                    "VALUES (?, ?, ?)",
                    (user_id, 1, "not_a_real_source"),
                )
                await db.commit()

    run_async(_check())


def test_init_db_is_idempotent(initialized_db):
    """Running init_db() a second time should be a no-op."""

    async def _check():
        from database import CURRENT_SCHEMA_VERSION, init_db

        await init_db()  # second call

        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT MAX(version) AS v FROM schema_version") as cur:
                row = await cur.fetchone()
            assert row["v"] == CURRENT_SCHEMA_VERSION
            assert row["v"] >= 11

            for tbl in _NEW_TABLES:
                assert await _table_exists(db, tbl), f"missing after rerun: {tbl}"

    run_async(_check())
