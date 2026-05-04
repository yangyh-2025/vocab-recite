"""Points service — central authority for granting and deducting points.

Mirrors services/membership.py grant_days pattern but uses point_ledger and
users.points. Source values must match the CHECK constraint on point_ledger.
"""
from __future__ import annotations

import logging
from typing import Literal, Optional

import aiosqlite
from database import get_db

logger = logging.getLogger(__name__)

PointSource = Literal["task", "checkin", "redeem", "admin", "referral", "easter_egg", "card", "agent"]
_VALID_SOURCES = {"task", "checkin", "redeem", "admin", "referral", "easter_egg", "card", "agent"}


async def grant_points(user_id: int, points: int, source: PointSource, ref_id: Optional[str] = None) -> int:
    """Atomically add points to user and write a positive ledger row. Returns new balance."""
    if points <= 0:
        raise ValueError("points必须为正整数")
    if source not in _VALID_SOURCES:
        raise ValueError(f"非法的points来源: {source}")
    async with get_db() as db:
        async with db.execute("SELECT points FROM users WHERE id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        if row is None:
            raise ValueError(f"用户不存在: {user_id}")
        new_balance = int(row["points"] or 0) + points
        await db.execute("UPDATE users SET points = ? WHERE id = ?", (new_balance, user_id))
        await db.execute(
            "INSERT INTO point_ledger (user_id, points, source, ref_id) VALUES (?, ?, ?, ?)",
            (user_id, points, source, ref_id),
        )
        await db.commit()
    logger.info("grant_points user=%s +%s source=%s ref=%s -> %s", user_id, points, source, ref_id, new_balance)
    return new_balance


async def deduct_points(user_id: int, points: int, source: PointSource, ref_id: Optional[str] = None) -> int:
    """Atomically deduct points; raise ValueError on insufficient balance."""
    if points <= 0:
        raise ValueError("points必须为正整数")
    if source not in _VALID_SOURCES:
        raise ValueError(f"非法的points来源: {source}")
    async with get_db() as db:
        async with db.execute("SELECT points FROM users WHERE id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        if row is None:
            raise ValueError(f"用户不存在: {user_id}")
        current = int(row["points"] or 0)
        if current < points:
            raise ValueError(f"积分不足: 当前 {current}, 需要 {points}")
        new_balance = current - points
        await db.execute("UPDATE users SET points = ? WHERE id = ?", (new_balance, user_id))
        await db.execute(
            "INSERT INTO point_ledger (user_id, points, source, ref_id) VALUES (?, ?, ?, ?)",
            (user_id, -points, source, ref_id),
        )
        await db.commit()
    logger.info("deduct_points user=%s -%s source=%s ref=%s -> %s", user_id, points, source, ref_id, new_balance)
    return new_balance


async def get_balance(user_id: int) -> int:
    async with get_db() as db:
        async with db.execute("SELECT points FROM users WHERE id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
    if row is None:
        raise ValueError(f"用户不存在: {user_id}")
    return int(row["points"] or 0)


async def list_ledger(user_id: int, *, limit: int = 20, offset: int = 0) -> list[dict]:
    """Return ledger rows sorted newest first.

    Each row carries a running balance (``balance_after``) computed from older
    rows up to and including the row, so the client can show the ledger like
    a bank statement.
    """
    if limit <= 0:
        return []
    if offset < 0:
        offset = 0
    async with get_db() as db:
        async with db.execute(
            """
            SELECT id, points AS delta, source, ref_id, created_at
            FROM point_ledger
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (user_id, limit, offset),
        ) as cur:
            page_rows = await cur.fetchall()
        if not page_rows:
            return []

        # Total of all entries strictly older than the oldest row in the page.
        oldest = page_rows[-1]
        async with db.execute(
            """
            SELECT COALESCE(SUM(points), 0) AS s
            FROM point_ledger
            WHERE user_id = ?
              AND (created_at < ? OR (created_at = ? AND id < ?))
            """,
            (user_id, oldest["created_at"], oldest["created_at"], oldest["id"]),
        ) as cur:
            base_row = await cur.fetchone()
        running = int((base_row and base_row["s"]) or 0)

    # Walk oldest-first to accumulate balance_after, then reverse for output.
    ascending = list(reversed(page_rows))
    out_asc: list[dict] = []
    for row in ascending:
        delta = int(row["delta"] or 0)
        running += delta
        created = row["created_at"]
        out_asc.append(
            {
                "id": int(row["id"]),
                "delta": delta,
                "source": row["source"],
                "ref_id": row["ref_id"],
                "description": None,
                "balance_after": running,
                "created_at": str(created) if created is not None else "",
            }
        )
    return list(reversed(out_asc))


async def count_ledger(user_id: int) -> int:
    async with get_db() as db:
        async with db.execute(
            "SELECT COUNT(*) AS c FROM point_ledger WHERE user_id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
    return int(row["c"] or 0) if row else 0


POINTS_PER_DAY = 1000


async def redeem_points(user_id: int, days: int) -> dict:
    """Spend `days * 1000` points to extend membership by `days` days."""
    if days < 1 or days > 365:
        raise ValueError("days必须在 1-365 之间")
    cost = days * POINTS_PER_DAY
    new_balance = await deduct_points(user_id, cost, "redeem", ref_id=f"redeem_points:{days}d")
    from services.membership import grant_days
    new_until = await grant_days(user_id, days, "code", ref_id=f"points_redeem:{days}d")
    return {
        "success": True,
        "days_granted": days,
        "points_spent": cost,
        "new_member_until": new_until,
        "points_balance": new_balance,
        "message": f"成功兑换 {days} 天会员",
    }
