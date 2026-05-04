"""End-to-end points test for source='agent'."""
from __future__ import annotations

import aiosqlite

from .conftest import run_async


async def _create_user(db_path: str) -> int:
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            """
            INSERT INTO users (username, email, password_hash, avatar)
            VALUES ('agent_points_user', 'agent_points@example.com', 'x', '🐱')
            """,
        )
        await db.commit()
        return cur.lastrowid


def test_grant_points_with_agent_source(initialized_db):
    async def _check():
        from services import points as points_service

        user_id = await _create_user(initialized_db)

        new_balance = await points_service.grant_points(
            user_id, 10, source="agent", ref_id="test-grant-1"
        )
        assert new_balance == 10

        async with aiosqlite.connect(initialized_db) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT points, source, ref_id FROM point_ledger "
                "WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            assert row is not None
            assert row["source"] == "agent"
            assert row["points"] == 10
            assert row["ref_id"] == "test-grant-1"

            async with db.execute(
                "SELECT points FROM users WHERE id = ?", (user_id,)
            ) as cur:
                user_row = await cur.fetchone()
            assert int(user_row["points"]) == 10

        new_balance = await points_service.grant_points(
            user_id, 5, source="agent", ref_id="test-grant-2"
        )
        assert new_balance == 15

    run_async(_check())
