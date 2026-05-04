"""W4-3 — orchestrator stamps user_tier + generator_version at run start.

Both columns landed in schema v12 but the orchestrator only ever wrote
``user_tier``. After the gap-fix the same UPDATE writes
``generator_version=GENERATOR_VERSION`` so that future A/B comparisons or
rollback decisions have a stable anchor on every row.
"""
from __future__ import annotations

import aiosqlite

from .conftest import run_async


async def _seed(db_path: str) -> tuple[int, int]:
    """Create one user + one agent_daily_runs row, return (user_id, run_id)."""
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO users (username, email, password_hash, avatar)
            VALUES ('genver_user', 'genver@example.com', 'x', '🐱')
            """
        )
        user_id = cur.lastrowid
        cur = await db.execute(
            """
            INSERT INTO agent_daily_runs
                (user_id, plan_date, status, priority)
            VALUES (?, '2026-05-04', 'queued', 'instant')
            """,
            (user_id,),
        )
        run_id = cur.lastrowid
        await db.commit()
    return int(user_id), int(run_id)


def test_persist_run_metadata_writes_both_columns(initialized_db):
    async def _check():
        from services.agent.orchestrator import (
            GENERATOR_VERSION,
            _persist_run_metadata,
        )
        from services.agent.types import AgentJob

        user_id, run_id = await _seed(initialized_db)
        job = AgentJob(
            job_id="test-job",
            user_id=user_id,
            plan_date="2026-05-04",
            priority="instant",
            run_id=run_id,
        )

        await _persist_run_metadata(job)

        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT user_tier, generator_version "
                "FROM agent_daily_runs WHERE id = ?",
                (run_id,),
            ) as cur:
                row = await cur.fetchone()
        assert row is not None
        # No member_until set on the seed user — should classify as 'free'.
        assert row["user_tier"] == "free", row["user_tier"]
        assert row["generator_version"] == GENERATOR_VERSION
        assert GENERATOR_VERSION.startswith("v"), GENERATOR_VERSION

    run_async(_check())


def test_persist_run_metadata_noop_when_run_id_missing(initialized_db):
    """If run_id is None (job never reached the INSERT stage), the helper
    must silently no-op rather than raising."""

    async def _check():
        from services.agent.orchestrator import _persist_run_metadata
        from services.agent.types import AgentJob

        job = AgentJob(
            job_id="orphan",
            user_id=999,
            plan_date="2026-05-04",
            priority="instant",
            run_id=None,
        )
        # Must not raise.
        await _persist_run_metadata(job)

    run_async(_check())
