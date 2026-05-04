"""Tests for the two weekly Agent tasks added in wave-3:

* ``weekly_agent_streak_5``  — longest consecutive complete-run streak in
  the user's current rolling week, capped at 5.
* ``weekly_agent_master_20`` — distinct words rated ``rate_2`` this week
  that were also pushed by the agent (i.e. exist in
  ``agent_daily_words`` for the same plan_date), capped at 20.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import aiosqlite

from .conftest import run_async


try:
    from zoneinfo import ZoneInfo  # type: ignore
    _SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover
    _SHANGHAI_TZ = timezone(timedelta(hours=8))


def _today_shanghai() -> date:
    return datetime.now(_SHANGHAI_TZ).date()


async def _create_user(db_path: str, username: str) -> int:
    """Insert a user whose signup anchor is today (Asia/Shanghai)."""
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


async def _week_bounds_for_today() -> tuple[date, date]:
    """Anchor = today, so the rolling week starts today and ends +6d."""
    start = _today_shanghai()
    return start, start + timedelta(days=6)


async def _insert_run(db_path: str, user_id: int, plan_date: date, status: str = "complete") -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT INTO agent_daily_runs (user_id, plan_date, status, priority)
            VALUES (?, ?, ?, 'cron')
            """,
            (user_id, plan_date.isoformat(), status),
        )
        await db.commit()


async def _insert_event(db_path: str, user_id: int, plan_date: date, word: str, event_type: str) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT INTO user_study_events (user_id, plan_date, word, event_type)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, plan_date.isoformat(), word, event_type),
        )
        await db.commit()


async def _insert_agent_word(db_path: str, user_id: int, plan_date: date, word: str) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT INTO agent_daily_words (user_id, plan_date, word, source, priority)
            VALUES (?, ?, ?, 'review', 0.0)
            """,
            (user_id, plan_date.isoformat(), word),
        )
        await db.commit()


def test_weekly_agent_streak_5_progress_zero_when_no_runs(initialized_db):
    async def _check():
        from services.tasks import get_task_progress

        user_id = await _create_user(initialized_db, "weekly_streak_zero")
        progress = await get_task_progress(user_id, "weekly_agent_streak_5")
        assert progress == 0

    run_async(_check())


def test_weekly_agent_streak_5_progress_caps_at_5(initialized_db):
    async def _check():
        from services.tasks import get_task_progress

        user_id = await _create_user(initialized_db, "weekly_streak_six")
        start, _end = await _week_bounds_for_today()
        # Insert 6 consecutive complete runs starting from week-start (Mon..Sat
        # of the rolling week). The longest streak is 6, but progress caps at 5.
        for i in range(6):
            await _insert_run(initialized_db, user_id, start + timedelta(days=i))
        progress = await get_task_progress(user_id, "weekly_agent_streak_5")
        assert progress == 5

    run_async(_check())


def test_weekly_agent_master_20_counts_only_pushed_words(initialized_db):
    async def _check():
        from services.tasks import get_task_progress

        user_id = await _create_user(initialized_db, "weekly_master_partial")
        start, _end = await _week_bounds_for_today()
        plan_date = start  # any day inside the rolling week

        # 22 distinct rate_2 events — only 15 of those words also exist in
        # agent_daily_words for the same plan_date.
        for idx in range(22):
            word = f"word_{idx:03d}"
            await _insert_event(initialized_db, user_id, plan_date, word, "rate_2")
            if idx < 15:
                await _insert_agent_word(initialized_db, user_id, plan_date, word)

        progress = await get_task_progress(user_id, "weekly_agent_master_20")
        assert progress == 15

    run_async(_check())


def test_weekly_agent_master_20_caps_at_20(initialized_db):
    async def _check():
        from services.tasks import get_task_progress

        user_id = await _create_user(initialized_db, "weekly_master_overflow")
        start, _end = await _week_bounds_for_today()
        plan_date = start

        # 25 distinct rate_2 events, all also pushed by the agent.
        for idx in range(25):
            word = f"agentword_{idx:03d}"
            await _insert_event(initialized_db, user_id, plan_date, word, "rate_2")
            await _insert_agent_word(initialized_db, user_id, plan_date, word)

        progress = await get_task_progress(user_id, "weekly_agent_master_20")
        assert progress == 20

    run_async(_check())
