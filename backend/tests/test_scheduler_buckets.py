"""W4-1 — cron_dispatch peak-shaves across user_id % 60 buckets.

Without this, every active user gets enqueued in the same second at 00:30
local; with DAU > a few hundred that would slam the LLM provider. The
scheduler now spreads the fan-out over an hour: bucket N is enqueued at
minute 00:30 + N.

These tests cover three invariants:

* The bucket selector returns exactly the users where ``user_id % 60 == N``.
* When the inter-bucket sleep is shrunk to zero, the dispatch loop still
  enqueues every active user once.
* When ``stop_event`` is already set, the dispatch exits without doing any
  enqueues — graceful shutdown is responsive within milliseconds.
"""
from __future__ import annotations

import asyncio
import types

import aiosqlite
import pytest

from .conftest import run_async


async def _seed_book(db_path: str) -> int:
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            "INSERT INTO word_books (name, description) "
            "VALUES ('test_book', 'bucket test')"
        )
        await db.commit()
        return int(cur.lastrowid)


async def _seed_users_with_plans(
    db_path: str, target_ids: list[int], book_id: int
) -> None:
    """Seed the given user_ids (with explicit ids) + an active plan for each.

    SQLite lets us insert with explicit AUTOINCREMENT ids as long as we
    supply the ``id`` column directly — useful for hitting specific
    bucket values like 1, 5, 61, 65.
    """
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = OFF")
        for uid in target_ids:
            await db.execute(
                """
                INSERT INTO users (id, username, email, password_hash, avatar)
                VALUES (?, ?, ?, 'x', '🐱')
                """,
                (uid, f"u_{uid}", f"u_{uid}@example.com"),
            )
            await db.execute(
                """
                INSERT INTO user_study_plans
                    (user_id, book_id, total_days, words_per_day,
                     start_date, is_active)
                VALUES (?, ?, 30, 10, '2026-05-01', 1)
                """,
                (uid, book_id),
            )
            # Seed a recent event so the "active within 14 days" filter
            # in _active_plan_users_in_bucket does not exclude this user.
            await db.execute(
                """
                INSERT INTO user_study_events
                    (user_id, plan_date, event_type, created_at)
                VALUES (?, '2026-05-04', 'article_open', datetime('now'))
                """,
                (uid,),
            )
        await db.commit()


def test_bucket_selector_filters_by_modulo(initialized_db):
    async def _check():
        from services.agent.scheduler import _active_plan_users_in_bucket

        book_id = await _seed_book(initialized_db)
        # Spread ids across two cycles so each bucket has a known set.
        await _seed_users_with_plans(
            initialized_db, [1, 2, 5, 60, 61, 62, 65], book_id
        )

        bucket_1 = await _active_plan_users_in_bucket(1)
        bucket_2 = await _active_plan_users_in_bucket(2)
        bucket_5 = await _active_plan_users_in_bucket(5)
        bucket_0 = await _active_plan_users_in_bucket(0)
        bucket_3 = await _active_plan_users_in_bucket(3)

        assert sorted(bucket_1) == [1, 61], bucket_1
        assert sorted(bucket_2) == [2, 62], bucket_2
        assert sorted(bucket_5) == [5, 65], bucket_5
        assert sorted(bucket_0) == [60], bucket_0  # 60 % 60 == 0
        assert bucket_3 == []

    run_async(_check())


def test_bucket_selector_rejects_out_of_range(initialized_db):
    async def _check():
        from services.agent.scheduler import _active_plan_users_in_bucket

        assert await _active_plan_users_in_bucket(-1) == []
        assert await _active_plan_users_in_bucket(60) == []
        assert await _active_plan_users_in_bucket(999) == []

    run_async(_check())


class _FakeRegistry:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def enqueue(self, *, user_id, plan_date, priority, reason):
        self.calls.append(
            {
                "user_id": int(user_id),
                "plan_date": plan_date,
                "priority": priority,
                "reason": reason,
            }
        )


def _make_app(registry, stop_event=None):
    app = types.SimpleNamespace()
    app.state = types.SimpleNamespace()
    app.state.agent_jobs = registry
    app.state.agent_scheduler_stop = stop_event
    return app


def test_dispatch_loops_all_buckets(initialized_db, monkeypatch):
    async def _check():
        import services.agent.scheduler as sched

        # Drop the inter-bucket sleep to zero so the test runs in <1s.
        monkeypatch.setattr(sched, "_BUCKET_INTERVAL_SECONDS", 0)

        book_id = await _seed_book(initialized_db)
        # Seed users in three different buckets.
        await _seed_users_with_plans(
            initialized_db, [1, 2, 61, 62, 119], book_id
        )

        registry = _FakeRegistry()
        # No stop_event — dispatch should run all 60 buckets and enqueue
        # every active user exactly once.
        app = _make_app(registry, stop_event=None)
        await sched._tick_cron_dispatch(app)

        enqueued_ids = sorted(c["user_id"] for c in registry.calls)
        assert enqueued_ids == [1, 2, 61, 62, 119], enqueued_ids
        # Every reason should encode the bucket number.
        for c in registry.calls:
            assert c["reason"].startswith("cron_00_30_b"), c["reason"]
            assert c["priority"] == "cron"

    run_async(_check())


def test_dispatch_breaks_on_stop_event(initialized_db, monkeypatch):
    async def _check():
        import services.agent.scheduler as sched

        monkeypatch.setattr(sched, "_BUCKET_INTERVAL_SECONDS", 0)

        book_id = await _seed_book(initialized_db)
        # User in bucket 5 — without stop_event we'd see them; with the
        # stop event pre-set, the loop short-circuits before bucket 5.
        await _seed_users_with_plans(initialized_db, [5], book_id)

        registry = _FakeRegistry()
        stop_event = asyncio.Event()
        stop_event.set()
        app = _make_app(registry, stop_event=stop_event)

        await sched._tick_cron_dispatch(app)

        # The check at the top of each bucket aborts immediately — so
        # bucket 5 is never reached and the user is NOT enqueued.
        assert registry.calls == [], registry.calls

    run_async(_check())


def test_dispatch_skips_when_no_registry(initialized_db):
    async def _check():
        import services.agent.scheduler as sched

        app = _make_app(registry=None)
        # Should log + return without raising.
        await sched._tick_cron_dispatch(app)

    run_async(_check())


def test_archive_tick_noop_off_first_of_month(initialized_db, monkeypatch):
    """The monthly_archive tick must do nothing on day != 1, even if the
    archiver function would otherwise run."""
    async def _check():
        import services.agent.scheduler as sched
        from datetime import datetime, timezone, timedelta

        # Force "today" to the 15th of any month.
        fixed_now = datetime(2026, 5, 15, 3, 0, tzinfo=timezone(timedelta(hours=8)))
        monkeypatch.setattr(sched, "_shanghai_now", lambda: fixed_now)

        called = {"n": 0}

        async def _fake_archive(days: int = 90):
            called["n"] += 1
            return 0

        # Patch the archiver entry point at import time.
        import services.agent.archiver as archiver
        monkeypatch.setattr(archiver, "archive_old_events", _fake_archive)

        app = _make_app(registry=None)
        await sched._tick_monthly_archive(app)
        assert called["n"] == 0

    run_async(_check())


def test_archive_tick_fires_on_first_of_month(initialized_db, monkeypatch):
    async def _check():
        import services.agent.scheduler as sched
        from datetime import datetime, timezone, timedelta

        fixed_now = datetime(2026, 6, 1, 3, 0, tzinfo=timezone(timedelta(hours=8)))
        monkeypatch.setattr(sched, "_shanghai_now", lambda: fixed_now)

        called = {"n": 0, "days": None}

        async def _fake_archive(days: int = 90):
            called["n"] += 1
            called["days"] = days
            return 7

        import services.agent.archiver as archiver
        monkeypatch.setattr(archiver, "archive_old_events", _fake_archive)

        app = _make_app(registry=None)
        await sched._tick_monthly_archive(app)

        assert called["n"] == 1
        assert called["days"] == 90

    run_async(_check())
