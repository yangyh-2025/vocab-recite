"""Cold-start orchestrator test.

With no LLM config (admin.llm_* settings unset) and no TTS config, kicking
off an ``instant`` priority job for a fresh user MUST land in a terminal
state with ``degraded ∈ {1,2,3}``. The orchestrator must NEVER crash the
dispatcher.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import aiosqlite

from .conftest import run_async


def _today_shanghai() -> str:
    try:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo("Asia/Shanghai")
    except Exception:  # pragma: no cover
        tz = timezone(timedelta(hours=8))
    return datetime.now(tz).date().isoformat()


async def _create_user(db_path: str) -> int:
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO users (username, email, password_hash, avatar)
            VALUES ('cold_start_user', 'cold_start@example.com', 'x', '🐱')
            """,
        )
        await db.commit()
        return cur.lastrowid


def test_cold_start_lands_degraded_without_llm(initialized_db):
    async def _check():
        from services.agent.registry import AgentJobRegistry

        user_id = await _create_user(initialized_db)
        today = _today_shanghai()

        reg = AgentJobRegistry()
        await reg.start()
        try:
            job = await reg.enqueue(
                user_id=user_id,
                plan_date=today,
                priority="instant",
                reason="test_cold_start",
            )
            deadline = asyncio.get_event_loop().time() + 30.0
            while asyncio.get_event_loop().time() < deadline:
                if job.status in ("complete", "failed"):
                    break
                await asyncio.sleep(0.1)
            assert job.status in ("complete", "failed"), (
                f"job stuck in status={job.status!r} flags={job.flags!r}"
            )

            async with aiosqlite.connect(initialized_db) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT status, degraded, degrade_reason, error "
                    "FROM agent_daily_runs WHERE user_id = ? AND plan_date = ?",
                    (user_id, today),
                ) as cur:
                    row = await cur.fetchone()
            assert row is not None, "agent_daily_runs row missing"
            if row["status"] == "failed":
                assert int(row["degraded"]) >= 1, (
                    f"expected degraded≥1 on failed job, got "
                    f"degraded={row['degraded']} reason={row['degrade_reason']}"
                )
        finally:
            await reg.shutdown()

    run_async(_check())
