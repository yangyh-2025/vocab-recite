"""W4-2 — archiver moves stale user_study_events rows to the archive table.

The hot table grows unbounded; the cold mirror landed in v12. This test
seeds two rows older than 90 days plus two fresh rows, runs the archiver
with the default cutoff, and asserts only the old rows migrated.
"""
from __future__ import annotations

import aiosqlite

from .conftest import run_async


async def _seed_user(db_path: str) -> int:
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO users (username, email, password_hash, avatar)
            VALUES ('archiver_user', 'archiver@example.com', 'x', '🐱')
            """
        )
        await db.commit()
        return int(cur.lastrowid)


async def _insert_event(
    db_path: str,
    user_id: int,
    word: str,
    *,
    days_ago: int,
) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            f"""
            INSERT INTO user_study_events
                (user_id, plan_date, word, event_type,
                 response_ms, payload, created_at)
            VALUES (?, '2026-05-04', ?, 'flip', NULL, NULL,
                    datetime('now', '-{int(days_ago)} days'))
            """,
            (user_id, word),
        )
        await db.commit()


async def _count(db_path: str, table: str) -> int:
    async with aiosqlite.connect(db_path) as db:
        async with db.execute(f"SELECT COUNT(*) FROM {table}") as cur:
            row = await cur.fetchone()
    return int(row[0])


def test_archiver_moves_only_old_rows(initialized_db):
    async def _check():
        from services.agent.archiver import archive_old_events

        user_id = await _seed_user(initialized_db)
        # Two rows older than 90 days, two within the window.
        await _insert_event(initialized_db, user_id, "alpha", days_ago=120)
        await _insert_event(initialized_db, user_id, "beta", days_ago=200)
        await _insert_event(initialized_db, user_id, "gamma", days_ago=10)
        await _insert_event(initialized_db, user_id, "delta", days_ago=1)

        moved = await archive_old_events(days=90)
        assert moved == 2, moved
        assert await _count(initialized_db, "user_study_events") == 2
        assert (
            await _count(initialized_db, "user_study_events_archive") == 2
        )

        # Hot table should keep only the recent words.
        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT word FROM user_study_events ORDER BY word"
            ) as cur:
                rows = [r["word"] for r in await cur.fetchall()]
            async with db.execute(
                "SELECT word, archived_at FROM user_study_events_archive "
                "ORDER BY word"
            ) as cur:
                arch = await cur.fetchall()
        assert rows == ["delta", "gamma"], rows
        assert [r["word"] for r in arch] == ["alpha", "beta"]
        # archived_at must be populated by the column default.
        for r in arch:
            assert r["archived_at"], r["archived_at"]

    run_async(_check())


def test_archiver_idempotent_when_nothing_to_move(initialized_db):
    async def _check():
        from services.agent.archiver import archive_old_events

        user_id = await _seed_user(initialized_db)
        await _insert_event(initialized_db, user_id, "fresh", days_ago=5)

        moved = await archive_old_events(days=90)
        assert moved == 0
        assert await _count(initialized_db, "user_study_events") == 1
        assert (
            await _count(initialized_db, "user_study_events_archive") == 0
        )

    run_async(_check())


def test_archiver_rejects_negative_days(initialized_db):
    async def _check():
        from services.agent.archiver import archive_old_events

        user_id = await _seed_user(initialized_db)
        await _insert_event(initialized_db, user_id, "any", days_ago=200)

        moved = await archive_old_events(days=-1)
        assert moved == 0
        # Refusal must NOT delete anything.
        assert await _count(initialized_db, "user_study_events") == 1
        assert (
            await _count(initialized_db, "user_study_events_archive") == 0
        )

    run_async(_check())
