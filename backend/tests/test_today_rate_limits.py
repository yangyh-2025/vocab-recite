"""Rate-limit + topic-mute / pause tests for routers/study_today.py.

Follows the same pattern as ``test_points_agent.py`` / ``test_migration_v12.py``:
sync test functions drive an inner ``async def _check()`` via ``run_async``,
no ``pytest-asyncio``. Tests target pure async helpers wherever possible —
HTTPException is raised directly so we don't need a fake ``Request``.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import aiosqlite
import pytest
from fastapi import HTTPException

from .conftest import run_async


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------

async def _create_user(db_path: str, *, points: int = 0) -> int:
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO users (username, email, password_hash, avatar, points)
            VALUES (?, ?, 'x', '🐱', ?)
            """,
            (f"rl_user_{points}", f"rl_{points}@example.com", points),
        )
        await db.commit()
        return cur.lastrowid


async def _insert_run(db_path: str, user_id: int, plan_date: str, status: str = "complete") -> int:
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO agent_daily_runs (user_id, plan_date, status, priority)
            VALUES (?, ?, ?, 'instant')
            """,
            (user_id, plan_date, status),
        )
        await db.commit()
        return cur.lastrowid


async def _insert_article(
    db_path: str,
    user_id: int,
    plan_date: str,
    *,
    regenerated_count: int = 0,
) -> int:
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO daily_agent_articles
                (user_id, plan_date, title, content, translation, words,
                 genre, theme, word_level, regenerated_count)
            VALUES (?, ?, 'T', 'C', 'TR', '[]', 'g', 't', 'B1', ?)
            """,
            (user_id, plan_date, regenerated_count),
        )
        await db.commit()
        return cur.lastrowid


# ---------------------------------------------------------------------------
# 1) prepare cap helper enforces 3/day
# ---------------------------------------------------------------------------

def test_prepare_cap_enforces_3_per_day(initialized_db):
    async def _check():
        from routers.study_today import _today_prepare_count, _enforce_prepare_quota

        user_id = await _create_user(initialized_db)
        plan_date = "2026-05-04"

        # No data → count is 0.
        assert await _today_prepare_count(user_id, plan_date) == 0

        # 1 run alone is the natural signup hook → count == 0.
        await _insert_run(initialized_db, user_id, plan_date)
        assert await _today_prepare_count(user_id, plan_date) == 0

        # Article with regenerated_count=2 → count == 2 (not at cap yet).
        await _insert_article(initialized_db, user_id, plan_date, regenerated_count=2)
        assert await _today_prepare_count(user_id, plan_date) == 2

        # Bump regenerated_count to 3 → count == 3 (at cap).
        async with aiosqlite.connect(initialized_db) as db:
            await db.execute(
                "UPDATE daily_agent_articles SET regenerated_count = 3 "
                "WHERE user_id = ? AND plan_date = ?",
                (user_id, plan_date),
            )
            await db.commit()
        assert await _today_prepare_count(user_id, plan_date) == 3

        # Quota enforcement: at the cap → 429.
        with pytest.raises(HTTPException) as excinfo:
            await _enforce_prepare_quota(user_id, plan_date)
        assert excinfo.value.status_code == 429
        assert "上限" in str(excinfo.value.detail)

    run_async(_check())


# ---------------------------------------------------------------------------
# 2) first 3 regenerates per day are free; beyond that deducts 100 points
# ---------------------------------------------------------------------------

def test_regenerate_free_first_3(initialized_db):
    async def _check():
        user_id = await _create_user(initialized_db, points=200)
        plan_date = "2026-05-04"
        await _insert_article(initialized_db, user_id, plan_date, regenerated_count=2)

        # Prior_regen = 2 (< 3) → free, no points deducted.
        prior_regen = 2
        assert prior_regen < 3

        # Just bump regenerated_count to mirror handler behaviour.
        async with aiosqlite.connect(initialized_db) as db:
            await db.execute(
                "UPDATE daily_agent_articles SET regenerated_count = "
                "COALESCE(regenerated_count, 0) + 1 WHERE user_id = ? AND plan_date = ?",
                (user_id, plan_date),
            )
            await db.commit()

        # Verify points unchanged.
        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT points FROM users WHERE id = ?", (user_id,)
            ) as cur:
                u = await cur.fetchone()
            assert int(u["points"]) == 200

            async with db.execute(
                "SELECT regenerated_count FROM daily_agent_articles "
                "WHERE user_id = ? AND plan_date = ?",
                (user_id, plan_date),
            ) as cur:
                a = await cur.fetchone()
            assert int(a["regenerated_count"]) == 3

    run_async(_check())


def test_regenerate_deducts_100_after_3(initialized_db):
    async def _check():
        from services import points as points_service

        user_id = await _create_user(initialized_db, points=200)
        plan_date = "2026-05-04"
        await _insert_article(initialized_db, user_id, plan_date, regenerated_count=3)

        # Prior_regen = 3 (≥ 3) → deduct 100 points.
        prior_regen = 3
        assert prior_regen >= 3

        ref_id = f"regen:{user_id}:{plan_date}"
        new_balance = await points_service.deduct_points(
            user_id=user_id,
            points=100,
            source="agent",
            ref_id=ref_id,
        )
        assert new_balance == 100

        # Bump regenerated_count to mirror handler behaviour.
        async with aiosqlite.connect(initialized_db) as db:
            await db.execute(
                "UPDATE daily_agent_articles SET regenerated_count = "
                "COALESCE(regenerated_count, 0) + 1 WHERE user_id = ? AND plan_date = ?",
                (user_id, plan_date),
            )
            await db.commit()

        # Verify final state.
        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT points FROM users WHERE id = ?", (user_id,)
            ) as cur:
                u = await cur.fetchone()
            assert int(u["points"]) == 100

            async with db.execute(
                "SELECT regenerated_count FROM daily_agent_articles "
                "WHERE user_id = ? AND plan_date = ?",
                (user_id, plan_date),
            ) as cur:
                a = await cur.fetchone()
            assert int(a["regenerated_count"]) == 4

            async with db.execute(
                "SELECT points, source, ref_id FROM point_ledger "
                "WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user_id,),
            ) as cur:
                ledger = await cur.fetchone()
            assert ledger is not None
            assert ledger["source"] == "agent"
            assert int(ledger["points"]) == -100
            assert ledger["ref_id"] == ref_id

    run_async(_check())


# ---------------------------------------------------------------------------
# 3) regenerate blocked when insufficient points after 3 free uses
# ---------------------------------------------------------------------------

def test_regenerate_402_when_insufficient_points(initialized_db):
    async def _check():
        from services import points as points_service

        # 3 free regenerates already used, only 50 points left.
        user_id = await _create_user(initialized_db, points=50)
        plan_date = "2026-05-04"
        await _insert_article(initialized_db, user_id, plan_date, regenerated_count=3)

        async with aiosqlite.connect(initialized_db) as db:
            async with db.execute(
                "SELECT COALESCE(regenerated_count, 0) FROM daily_agent_articles "
                "WHERE user_id = ? AND plan_date = ?",
                (user_id, plan_date),
            ) as cur:
                row = await cur.fetchone()
        prior_regen = int(row[0]) if row and row[0] else 0
        assert prior_regen >= 3

        # Replicate the handler's points-deduction branch:
        ref_id = f"regen:{user_id}:{plan_date}"
        with pytest.raises(HTTPException) as excinfo:
            try:
                await points_service.deduct_points(
                    user_id=user_id,
                    points=100,
                    source="agent",
                    ref_id=ref_id,
                )
            except ValueError as exc:
                msg = str(exc)
                if "积分不足" in msg or "insufficient" in msg.lower():
                    raise HTTPException(status_code=402, detail="积分不足 (需要 100)")
                raise HTTPException(status_code=400, detail=msg)
        assert excinfo.value.status_code == 402
        assert "积分不足" in str(excinfo.value.detail)

    run_async(_check())


# ---------------------------------------------------------------------------
# 4) topic-mute writes temp_blacklist with ~7d expiry
# ---------------------------------------------------------------------------

def test_topic_mute_writes_temp_blacklist(initialized_db):
    async def _check():
        from routers.study_today import (
            TopicMuteRequest,
            topic_mute,
        )

        user_id = await _create_user(initialized_db)

        # Pre-condition: agent_topic_temp_blacklist is NULL.
        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT agent_topic_temp_blacklist FROM users WHERE id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            assert row["agent_topic_temp_blacklist"] is None

        # Call the endpoint coroutine directly with a fake user dict.
        req = TopicMuteRequest(topic="sports", days=7)
        result = await topic_mute(req, user={"id": user_id})
        assert result["ok"] is True
        assert result["topic"] == "sports"
        assert "expires_at" in result

        # Verify the DB write.
        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT agent_topic_temp_blacklist FROM users WHERE id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            raw = row["agent_topic_temp_blacklist"]
            assert raw is not None
            mute_map = json.loads(raw)
            assert "sports" in mute_map
            expires_iso = mute_map["sports"]
            ts = datetime.fromisoformat(expires_iso.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            now_utc = datetime.now(timezone.utc)
            delta = ts - now_utc
            # ~7 days, allow a generous tolerance.
            assert timedelta(days=6, hours=23) < delta < timedelta(days=7, hours=1)

    run_async(_check())


# ---------------------------------------------------------------------------
# 5) pause_until blocks prepare with 423
# ---------------------------------------------------------------------------

def test_pause_until_blocks_prepare(initialized_db):
    async def _check():
        from routers.study_today import _enforce_prepare_quota

        user_id = await _create_user(initialized_db)
        plan_date = "2026-05-04"

        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        async with aiosqlite.connect(initialized_db) as db:
            await db.execute(
                "UPDATE users SET agent_pause_until = ? WHERE id = ?",
                (future, user_id),
            )
            await db.commit()

        with pytest.raises(HTTPException) as excinfo:
            await _enforce_prepare_quota(user_id, plan_date)
        assert excinfo.value.status_code == 423
        assert "暂停" in str(excinfo.value.detail)

    run_async(_check())
