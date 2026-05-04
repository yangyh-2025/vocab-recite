"""Tests for admin replay + budget PUT endpoints (Wave 3 W4).

Calls the underlying handler functions directly to bypass FastAPI's
auth dependency. The handlers in ``routers.admin_agent`` are plain
``async def`` functions, so we can pass ``Request``-like stubs and a
fake admin dict.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import aiosqlite
import pytest
from fastapi import HTTPException

from .conftest import run_async


def _today_shanghai() -> str:
    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo("Asia/Shanghai")
    except Exception:  # pragma: no cover
        tz = timezone(timedelta(hours=8))
    return datetime.now(tz).date().isoformat()


class _FakeJob:
    def __init__(self, user_id: int, plan_date: str, priority: str, reason: str):
        self.job_id = "fake-job-id"
        self.user_id = user_id
        self.plan_date = plan_date
        self.priority = priority
        self.status = "queued"
        self.flags: dict = {}
        self.error = None
        self.reason = reason


class _FakeRegistry:
    def __init__(self):
        self.calls: list[dict] = []

    async def enqueue(self, *, user_id: int, plan_date: str, priority: str, reason: str = ""):
        self.calls.append(
            {
                "user_id": user_id,
                "plan_date": plan_date,
                "priority": priority,
                "reason": reason,
            }
        )
        return _FakeJob(user_id, plan_date, priority, reason)

    def snapshot(self, job) -> dict:
        return {
            "job_id": job.job_id,
            "user_id": job.user_id,
            "plan_date": job.plan_date,
            "priority": job.priority,
            "status": job.status,
        }


def _make_request(reg: Any | None) -> SimpleNamespace:
    """Build a minimal stand-in for ``fastapi.Request``.

    The handler only needs ``request.app.state.agent_jobs``.
    """
    state = SimpleNamespace(agent_jobs=reg)
    app = SimpleNamespace(state=state)
    return SimpleNamespace(app=app)


# ---------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------

def test_replay_404_for_unknown_run(initialized_db):
    from routers.admin_agent import replay_agent_run

    async def _check():
        request = _make_request(_FakeRegistry())
        with pytest.raises(HTTPException) as exc:
            await replay_agent_run(run_id=99999, request=request, _={"id": 1})
        assert exc.value.status_code == 404

    run_async(_check())


def test_replay_enqueues_instant_job(initialized_db):
    from routers.admin_agent import replay_agent_run

    async def _check():
        # Insert a user + an agent_daily_runs row for today.
        today = _today_shanghai()
        async with aiosqlite.connect(initialized_db) as db:
            cur = await db.execute(
                "INSERT INTO users (username, email, password_hash, avatar) "
                "VALUES ('replay_user', 'replay@example.com', 'x', '🐱')",
            )
            user_id = cur.lastrowid
            cur = await db.execute(
                """
                INSERT INTO agent_daily_runs
                    (user_id, plan_date, status, priority)
                VALUES (?, ?, 'complete', 'cron')
                """,
                (user_id, today),
            )
            run_id = cur.lastrowid
            await db.commit()

        reg = _FakeRegistry()
        request = _make_request(reg)
        result = await replay_agent_run(run_id=run_id, request=request, _={"id": 1})

        assert "job" in result
        assert len(reg.calls) == 1
        call = reg.calls[0]
        assert call["priority"] == "instant"
        assert call["reason"] == "admin_replay"
        assert call["user_id"] == user_id
        assert call["plan_date"] == today

    run_async(_check())


# ---------------------------------------------------------------------------
# Budget PUT
# ---------------------------------------------------------------------------

def test_budget_put_creates_row_when_missing(initialized_db):
    from routers.admin_agent import update_agent_budget, BudgetUpdateRequest

    async def _check():
        body = BudgetUpdateRequest(llm_limit=999999)
        result = await update_agent_budget(body=body, _={"id": 1})
        assert result["budget"] is not None
        assert result["budget"]["llm_limit"] == 999999

        today = _today_shanghai()
        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT stat_date, llm_limit FROM agent_daily_budget WHERE stat_date = ?",
                (today,),
            ) as cur:
                row = await cur.fetchone()
        assert row is not None
        assert row["stat_date"] == today
        assert int(row["llm_limit"]) == 999999

    run_async(_check())


def test_budget_put_updates_existing_row(initialized_db):
    from routers.admin_agent import update_agent_budget, BudgetUpdateRequest

    async def _check():
        today = _today_shanghai()
        async with aiosqlite.connect(initialized_db) as db:
            await db.execute(
                """
                INSERT INTO agent_daily_budget
                    (stat_date, llm_limit, tts_limit, llm_tokens, tts_chars,
                     run_count, fail_count)
                VALUES (?, 100, 200, 0, 0, 0, 0)
                """,
                (today,),
            )
            await db.commit()

        body = BudgetUpdateRequest(tts_limit=500)
        result = await update_agent_budget(body=body, _={"id": 1})
        assert result["budget"]["llm_limit"] == 100
        assert result["budget"]["tts_limit"] == 500

        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT llm_limit, tts_limit FROM agent_daily_budget WHERE stat_date = ?",
                (today,),
            ) as cur:
                row = await cur.fetchone()
        assert int(row["llm_limit"]) == 100
        assert int(row["tts_limit"]) == 500

    run_async(_check())
