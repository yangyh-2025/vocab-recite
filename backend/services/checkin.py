"""Daily check-in service.

Implements the streak / milestone reward logic for the 文章背词 product.

Business rules
--------------
- A "check-in date" is the local date in **Asia/Shanghai** (YYYY-MM-DD).
- Streak day calculation:
    * If the user checked in **yesterday** (Shanghai date - 1 day):
      ``streak_day = yesterday.streak_day + 1``.
    * Otherwise (gap >= 1 day, or first check-in ever): ``streak_day = 1``.
- Milestone rewards (extra membership days on top of streak day check-in):
    day 7 -> +1, day 14 -> +1, day 30 -> +3, day 60 -> +5, day 100 -> +7.
    After day 100 the cycle resets — the next consecutive check-in starts at
    day 1 again.
- Cap: at most ``CAP_DAYS_IN_WINDOW`` (17) days granted per rolling
  ``WINDOW_DAYS`` (100) days from the ``checkin`` source.

The service is idempotent at the day boundary: the UNIQUE(user_id, checkin_date)
constraint protects against concurrent requests, and we surface a Chinese-
friendly ``ValueError`` when the user has already checked in today.
"""

from __future__ import annotations

import logging
from calendar import monthrange
from datetime import date, timedelta
from datetime import date as _date
from typing import Optional
from zoneinfo import ZoneInfo

import aiosqlite

from database import get_db

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Public constants
# ---------------------------------------------------------------------------

REWARD_TABLE: dict[int, int] = {7: 1, 14: 1, 30: 3, 60: 5, 100: 7}
WINDOW_DAYS: int = 100
CAP_DAYS_IN_WINDOW: int = 17

_SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
_MILESTONES: tuple[int, ...] = tuple(sorted(REWARD_TABLE.keys()))


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------

def _today_shanghai_date() -> date:
    """Return today's :class:`date` in Asia/Shanghai."""
    from datetime import datetime

    return datetime.now(_SHANGHAI_TZ).date()


async def get_today_shanghai() -> str:
    """Return today's date in Asia/Shanghai as ``YYYY-MM-DD``."""
    return _today_shanghai_date().isoformat()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _next_milestone(after: int) -> Optional[int]:
    """Return the smallest milestone strictly greater than ``after``."""
    for m in _MILESTONES:
        if m > after:
            return m
    return None


async def _row_for_date(
    db: aiosqlite.Connection, user_id: int, day: str
) -> Optional[aiosqlite.Row]:
    async with db.execute(
        "SELECT streak_day FROM user_checkins WHERE user_id = ? AND checkin_date = ?",
        (user_id, day),
    ) as cur:
        return await cur.fetchone()


async def _latest_row(
    db: aiosqlite.Connection, user_id: int
) -> Optional[aiosqlite.Row]:
    async with db.execute(
        """
        SELECT checkin_date, streak_day
        FROM user_checkins
        WHERE user_id = ?
        ORDER BY checkin_date DESC
        LIMIT 1
        """,
        (user_id,),
    ) as cur:
        return await cur.fetchone()


async def _granted_in_window(user_id: int) -> int:
    """Total days granted from the ``checkin`` source in the rolling window.

    Falls back to a direct DB query if the membership service cannot be
    imported, so the check-in path remains usable in isolation.
    """
    try:
        from services.membership import total_granted_days_in_period  # lazy
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("membership service unavailable, falling back: %s", exc)
        async with get_db() as db:
            async with db.execute(
                """
                SELECT COALESCE(SUM(days_granted), 0) AS total
                FROM user_checkins
                WHERE user_id = ?
                  AND checkin_date >= date('now', ?, 'localtime')
                """,
                (user_id, f"-{WINDOW_DAYS} day"),
            ) as cur:
                row = await cur.fetchone()
                return int(row["total"] if row else 0)
    return int(await total_granted_days_in_period(user_id, "checkin", WINDOW_DAYS))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def get_checkin_status(user_id: int) -> dict:
    """Return today's check-in status for ``user_id``.

    Shape::

        {
            'checked_in_today': bool,
            'current_streak': int,
            'next_milestone': int | None,
            'total_granted_recent': int,
            'today': 'YYYY-MM-DD',
        }
    """
    today = _today_shanghai_date()
    yesterday = (today - timedelta(days=1)).isoformat()
    today_str = today.isoformat()

    async with get_db() as db:
        today_row = await _row_for_date(db, user_id, today_str)
        latest = await _latest_row(db, user_id)

    checked_in_today = today_row is not None

    current_streak = 0
    if latest is not None:
        latest_date = latest["checkin_date"]
        if latest_date == today_str or latest_date == yesterday:
            current_streak = int(latest["streak_day"])

    if checked_in_today:
        effective = current_streak
    else:
        # Streak only "counts" toward today's next milestone if it is still
        # alive (latest check-in was yesterday). Otherwise treat it as broken.
        effective = current_streak

    total_granted_recent = await _granted_in_window(user_id)

    return {
        "checked_in_today": checked_in_today,
        "current_streak": current_streak,
        "next_milestone": _next_milestone(effective),
        "total_granted_recent": total_granted_recent,
        "today": today_str,
    }


async def perform_checkin(user_id: int) -> dict:
    """Record today's check-in and grant any milestone reward.

    Raises :class:`ValueError` with ``'今日已签到'`` if the user has already
    checked in for today (either via a prior call or a concurrent request
    that won the UNIQUE race).
    """
    today = _today_shanghai_date()
    yesterday_str = (today - timedelta(days=1)).isoformat()
    today_str = today.isoformat()

    async with get_db() as db:
        # Fast-path duplicate detection — avoids a wasted INSERT in the common
        # "double-tap" UI scenario.
        existing = await _row_for_date(db, user_id, today_str)
        if existing is not None:
            raise ValueError("今日已签到")

        prev_row = await _row_for_date(db, user_id, yesterday_str)
        if prev_row is None:
            streak_day = 1
        else:
            prev_streak = int(prev_row["streak_day"])
            # Day-100 reset: next consecutive day starts a fresh cycle.
            streak_day = 1 if prev_streak >= 100 else prev_streak + 1

        extra = REWARD_TABLE.get(streak_day, 0)

        # Apply the rolling-window cap. We compute granted-in-window outside
        # the transaction to keep the SQL simple; a small race here would at
        # worst grant one extra day above the cap, which is acceptable.
        already = await _granted_in_window(user_id)
        if extra > 0:
            remaining = max(0, CAP_DAYS_IN_WINDOW - already)
            days_granted = min(extra, remaining)
        else:
            days_granted = 0

        try:
            await db.execute(
                """
                INSERT INTO user_checkins (user_id, checkin_date, streak_day, days_granted)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, today_str, streak_day, days_granted),
            )
            await db.commit()
        except aiosqlite.IntegrityError as exc:
            # A concurrent request inserted today's row first.
            logger.info("checkin race for user %s: %s", user_id, exc)
            raise ValueError("今日已签到") from exc

    if days_granted > 0:
        try:
            from services.membership import grant_days  # lazy
            await grant_days(user_id, days_granted, "checkin", today_str)
        except Exception as exc:
            # Failure to grant should not undo the streak record. Log and
            # surface the user-facing days_granted as 0 to stay truthful.
            logger.warning(
                "grant_days failed for user %s (%s days): %s",
                user_id,
                days_granted,
                exc,
            )
            days_granted = 0

    if days_granted > 0:
        message = f"签到成功，获得{days_granted}天会员奖励!"
    else:
        message = "签到成功！"

    return {
        "success": True,
        "streak_day": streak_day,
        "days_granted": days_granted,
        "message": message,
        "next_milestone": _next_milestone(streak_day),
    }


async def get_calendar(user_id: int, year: int, month: int) -> dict:
    """Return month-grid check-in calendar plus today's reward preview.

    Shape::
        {
            'month': 'YYYY-MM',
            'today': 'YYYY-MM-DD',
            'days': [
                {'date': 'YYYY-MM-DD', 'checked': bool, 'days_granted': int,
                 'is_milestone': bool, 'is_today': bool, 'is_future': bool},
                ...
            ],
            'current_streak': int,
            'checked_in_today': bool,
            'today_reward_days': int,
            'next_milestone': int | None,
            'days_to_next': int | None,
        }
    """
    today_str = _today_shanghai_date().isoformat()
    first = _date(year, month, 1)
    last_day = monthrange(year, month)[1]
    last = _date(year, month, last_day)

    async with get_db() as db:
        async with db.execute(
            """
            SELECT checkin_date, streak_day, days_granted FROM user_checkins
            WHERE user_id = ? AND checkin_date BETWEEN ? AND ?
            """,
            (user_id, first.isoformat(), last.isoformat()),
        ) as cur:
            rows = await cur.fetchall()
    by_date = {r["checkin_date"]: r for r in rows}

    days: list[dict] = []
    for d in range(1, last_day + 1):
        ds = _date(year, month, d).isoformat()
        row = by_date.get(ds)
        checked = row is not None
        days_granted = int(row["days_granted"] or 0) if row else 0
        is_milestone = bool(row and int(row["streak_day"] or 0) in REWARD_TABLE)
        is_today = ds == today_str
        is_future = ds > today_str
        days.append(
            {
                "date": ds,
                "checked": checked,
                "days_granted": days_granted,
                "is_milestone": is_milestone,
                "is_today": is_today,
                "is_future": is_future,
            }
        )

    status = await get_checkin_status(user_id)
    current_streak = int(status.get("current_streak", 0))
    checked_in_today = bool(status.get("checked_in_today", False))
    next_milestone = status.get("next_milestone")

    # Reward the user would get if they checked in right now.
    next_streak = current_streak + (0 if checked_in_today else 1)
    today_reward_days = REWARD_TABLE.get(next_streak, 0)

    days_to_next: Optional[int] = None
    if isinstance(next_milestone, int):
        # Days remaining = next_milestone - effective streak (already-counted today).
        effective = current_streak if checked_in_today else current_streak
        days_to_next = max(0, next_milestone - effective)

    return {
        "month": f"{year:04d}-{month:02d}",
        "today": today_str,
        "days": days,
        "current_streak": current_streak,
        "checked_in_today": checked_in_today,
        "today_reward_days": today_reward_days,
        "next_milestone": next_milestone,
        "days_to_next": days_to_next,
    }
