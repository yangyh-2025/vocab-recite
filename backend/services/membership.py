"""Membership service — central authority for granting and reading member days.

All other services (codes, tasks, checkin, easter-egg, admin) call into this
module so that membership math and the ``membership_grants`` ledger stay
consistent.

Time model
----------
We store ``users.member_until`` and ``membership_grants.created_at`` as naive
UTC strings in ``'%Y-%m-%d %H:%M:%S'`` format. Lexicographic compare against
SQLite ``datetime('now')`` therefore Just Works, and Python parses the same
strings back via ``datetime.strptime``.

Granting is additive on top of whichever is later — *now* or the user's current
``member_until`` — so back-to-back grants always extend the timeline forward
and never silently shrink it.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta
from typing import Literal, Optional

from database import get_db

logger = logging.getLogger(__name__)


GrantSource = Literal["trial", "task", "checkin", "code", "easter_egg", "admin", "rebind", "referral"]

_VALID_SOURCES = {"trial", "task", "checkin", "code", "easter_egg", "admin", "rebind", "referral"}
_DT_FORMAT = "%Y-%m-%d %H:%M:%S"
_TRIAL_DAYS = 7
_EASTER_EGG_SCHOOL = "国际关系学院"
_EASTER_EGG_DAYS = 7


def _utcnow() -> datetime:
    return datetime.utcnow().replace(microsecond=0)


def _format_dt(dt: datetime) -> str:
    return dt.strftime(_DT_FORMAT)


def _parse_dt(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.strptime(s, _DT_FORMAT)
    except ValueError:
        # Tolerate fractional seconds or 'T' separators just in case.
        try:
            return datetime.strptime(s[:19].replace("T", " "), _DT_FORMAT)
        except ValueError:
            logger.warning("Unable to parse member_until value: %r", s)
            return None


async def grant_days(
    user_id: int,
    days: int,
    source: GrantSource,
    ref_id: Optional[str] = None,
) -> str:
    """Atomically extend membership and write a ledger row.

    Returns the new ``member_until`` as a ``'%Y-%m-%d %H:%M:%S'`` UTC string.
    """
    if days <= 0:
        raise ValueError("days必须为正整数")
    if source not in _VALID_SOURCES:
        raise ValueError(f"非法的grant来源: {source}")

    async with get_db() as db:
        async with db.execute(
            "SELECT member_until FROM users WHERE id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            raise ValueError(f"用户不存在: {user_id}")

        now = _utcnow()
        current = _parse_dt(row["member_until"])
        base = current if current and current > now else now
        new_until = base + timedelta(days=days)
        new_until_str = _format_dt(new_until)

        await db.execute(
            "UPDATE users SET member_until = ? WHERE id = ?",
            (new_until_str, user_id),
        )
        await db.execute(
            """
            INSERT INTO membership_grants (user_id, days, source, ref_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, days, source, ref_id, _format_dt(now)),
        )
        await db.commit()

    logger.info(
        "grant_days user=%s days=%s source=%s ref_id=%s -> %s",
        user_id, days, source, ref_id, new_until_str,
    )
    return new_until_str


async def get_membership_status(user_id: int) -> dict:
    """Read-only snapshot of the user's membership."""
    async with get_db() as db:
        async with db.execute(
            "SELECT member_until, has_used_trial FROM users WHERE id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
    if row is None:
        raise ValueError(f"用户不存在: {user_id}")

    now = _utcnow()
    member_until = _parse_dt(row["member_until"])
    if member_until and member_until > now:
        seconds = (member_until - now).total_seconds()
        days_left = max(1, math.ceil(seconds / 86400))
        is_member = True
        member_until_str = _format_dt(member_until)
    else:
        days_left = 0
        is_member = False
        member_until_str = _format_dt(member_until) if member_until else None

    return {
        "is_member": is_member,
        "member_until": member_until_str,
        "days_left": days_left,
        "has_used_trial": bool(row["has_used_trial"]),
    }


async def start_trial(user_id: int) -> Optional[str]:
    """Idempotently grant the 7-day trial. Returns ``None`` if already used."""
    async with get_db() as db:
        async with db.execute(
            "SELECT has_used_trial FROM users WHERE id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            raise ValueError(f"用户不存在: {user_id}")
        if row["has_used_trial"]:
            return None

        # Re-check inside the same connection to prevent double-grant races.
        cur = await db.execute(
            "UPDATE users SET has_used_trial = 1 WHERE id = ? AND has_used_trial = 0",
            (user_id,),
        )
        if cur.rowcount == 0:
            await db.commit()
            return None
        await db.commit()

    try:
        new_until = await grant_days(user_id, _TRIAL_DAYS, "trial")
    except Exception:
        # Roll back the flag if granting fails so the user can retry.
        async with get_db() as db:
            await db.execute(
                "UPDATE users SET has_used_trial = 0 WHERE id = ?", (user_id,)
            )
            await db.commit()
        raise

    logger.info("start_trial user=%s -> %s", user_id, new_until)
    return new_until


async def apply_easter_egg(user_id: int, school: str) -> Optional[str]:
    """Grant the school easter-egg bonus once per user."""
    if school != _EASTER_EGG_SCHOOL:
        return None

    async with get_db() as db:
        async with db.execute(
            "SELECT has_easter_egg_used FROM users WHERE id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            raise ValueError(f"用户不存在: {user_id}")
        if row["has_easter_egg_used"]:
            return None

        cur = await db.execute(
            "UPDATE users SET has_easter_egg_used = 1 "
            "WHERE id = ? AND has_easter_egg_used = 0",
            (user_id,),
        )
        if cur.rowcount == 0:
            await db.commit()
            return None
        await db.commit()

    try:
        new_until = await grant_days(user_id, _EASTER_EGG_DAYS, "easter_egg")
    except Exception:
        async with get_db() as db:
            await db.execute(
                "UPDATE users SET has_easter_egg_used = 0 WHERE id = ?", (user_id,)
            )
            await db.commit()
        raise

    logger.info("apply_easter_egg user=%s -> %s", user_id, new_until)
    return new_until


async def total_granted_days_via_tasks(user_id: int) -> int:
    """Sum of days granted with ``source='task'`` (used for the task cap)."""
    async with get_db() as db:
        async with db.execute(
            """
            SELECT COALESCE(SUM(days), 0) AS total
            FROM membership_grants
            WHERE user_id = ? AND source = 'task'
            """,
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
    return int(row["total"] or 0)


async def total_granted_days_in_period(
    user_id: int,
    source: GrantSource,
    days_back: int,
) -> int:
    """Sum days granted from ``source`` within the last ``days_back`` days."""
    if source not in _VALID_SOURCES:
        raise ValueError(f"非法的grant来源: {source}")
    if days_back <= 0:
        return 0

    cutoff = _format_dt(_utcnow() - timedelta(days=days_back))
    async with get_db() as db:
        async with db.execute(
            """
            SELECT COALESCE(SUM(days), 0) AS total
            FROM membership_grants
            WHERE user_id = ? AND source = ? AND created_at >= ?
            """,
            (user_id, source, cutoff),
        ) as cur:
            row = await cur.fetchone()
    return int(row["total"] or 0)
