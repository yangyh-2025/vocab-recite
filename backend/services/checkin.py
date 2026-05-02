"""Daily check-in service.

Implements the streak / milestone reward logic for the 文中背单词 product.

Business rules
--------------
- A "check-in date" is the local date in **Asia/Shanghai** (YYYY-MM-DD).
- Streak day calculation:
    * If the user checked in **yesterday** (Shanghai date - 1 day):
      ``streak_day = yesterday.streak_day + 1``.
    * Otherwise (gap >= 1 day, or first check-in ever): ``streak_day = 1``.
- After day 30 the cycle resets — the next consecutive day starts at day 1 again.
- Daily base reward: random 50-200 points.
- Streak bonus rewards (on top of daily base):
    day 3 -> +200~500, day 7 -> +500~1000, day 14 -> +1000~2000, day 30 -> +3000~5000.
    After day 30 the cycle continues (day 31 = base only, day 33 = +200~500, etc.).
- Points are awarded via points_service.grant_points(user_id, points, 'checkin', date_string).
- No rolling window cap.

The service is idempotent at the day boundary: the UNIQUE(user_id, checkin_date)
constraint protects against concurrent requests, and we surface a Chinese-
friendly ``ValueError`` when the user has already checked in today.
"""

from __future__ import annotations

import logging
import random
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

# Streak bonus table: streak_day -> (min_points, max_points)
STREAK_BONUS_TABLE: dict[int, tuple[int, int]] = {
    3: (200, 500),
    7: (500, 1000),
    14: (1000, 2000),
    30: (3000, 5000),
}

_SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
_STREAK_BONUS_DAYS: tuple[int, ...] = tuple(sorted(STREAK_BONUS_TABLE.keys()))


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

def _next_streak_bonus(after: int) -> Optional[int]:
    """Return the smallest streak bonus day strictly greater than ``after``."""
    for m in _STREAK_BONUS_DAYS:
        if m > after:
            return m
    return None


def _is_streak_bonus_day(streak_day: int) -> bool:
    """Check if the given streak day qualifies for a bonus."""
    return streak_day in STREAK_BONUS_TABLE


def _compute_streak_bonus_points(streak_day: int) -> int:
    """Return the random bonus points for a streak bonus day, or 0."""
    bonus_range = STREAK_BONUS_TABLE.get(streak_day)
    if bonus_range is None:
        return 0
    min_pts, max_pts = bonus_range
    return random.randint(min_pts, max_pts)


def _compute_total_points(streak_day: int) -> int:
    """Compute total points for a check-in: base (50-200) + streak bonus if applicable."""
    base = random.randint(50, 200)
    bonus = _compute_streak_bonus_points(streak_day)
    return base + bonus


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


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def get_checkin_status(user_id: int) -> dict:
    """Return today's check-in status for ``user_id``.

    Shape::

        {
            'checked_in_today': bool,
            'current_streak': int,
            'next_streak_bonus': int | None,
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
        effective = current_streak

    return {
        "checked_in_today": checked_in_today,
        "current_streak": current_streak,
        "next_streak_bonus": _next_streak_bonus(effective),
        "today": today_str,
    }


async def perform_checkin(user_id: int) -> dict:
    """Record today's check-in and grant points.

    Raises :class:`ValueError` with ``'今日已签到'`` if the user has already
    checked in for today (either via a prior call or a concurrent request
    that won the UNIQUE race).
    """
    today = _today_shanghai_date()
    yesterday_str = (today - timedelta(days=1)).isoformat()
    today_str = today.isoformat()

    async with get_db() as db:
        # Fast-path duplicate detection
        existing = await _row_for_date(db, user_id, today_str)
        if existing is not None:
            raise ValueError("今日已签到")

        prev_row = await _row_for_date(db, user_id, yesterday_str)
        if prev_row is None:
            streak_day = 1
        else:
            prev_streak = int(prev_row["streak_day"])
            # Day-30 reset: next consecutive day starts a fresh cycle.
            streak_day = 1 if prev_streak >= 30 else prev_streak + 1

        points_granted = _compute_total_points(streak_day)

        try:
            await db.execute(
                """
                INSERT INTO user_checkins (user_id, checkin_date, streak_day, points_granted)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, today_str, streak_day, points_granted),
            )
            await db.commit()
        except aiosqlite.IntegrityError as exc:
            logger.info("checkin race for user %s: %s", user_id, exc)
            raise ValueError("今日已签到") from exc

    # Grant points via points service
    try:
        from services.points import grant_points  # lazy
        await grant_points(user_id, points_granted, "checkin", today_str)
    except Exception as exc:
        logger.warning(
            "grant_points failed for user %s (%s points): %s",
            user_id,
            points_granted,
            exc,
        )
        points_granted = 0

    if points_granted > 0:
        message = f"签到成功，获得{points_granted}积分!"
    else:
        message = "签到成功！"

    return {
        "success": True,
        "streak_day": streak_day,
        "points_granted": points_granted,
        "message": message,
        "next_streak_bonus": _next_streak_bonus(streak_day),
    }


async def get_calendar(user_id: int, year: int, month: int) -> dict:
    """Return month-grid check-in calendar plus today's reward preview.

    Shape::
        {
            'month': 'YYYY-MM',
            'today': 'YYYY-MM-DD',
            'days': [
                {'date': 'YYYY-MM-DD', 'checked': bool, 'points_granted': int,
                 'is_streak_bonus': bool, 'is_today': bool, 'is_future': bool},
                ...
            ],
            'current_streak': int,
            'checked_in_today': bool,
            'today_reward_points': int,
            'next_streak_bonus': int | None,
            'days_to_next_bonus': int | None,
        }
    """
    today_str = _today_shanghai_date().isoformat()
    first = _date(year, month, 1)
    last_day = monthrange(year, month)[1]
    last = _date(year, month, last_day)

    async with get_db() as db:
        async with db.execute(
            """
            SELECT checkin_date, streak_day, points_granted FROM user_checkins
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
        points_granted = int(row["points_granted"] or 0) if row else 0
        is_streak_bonus = bool(row and int(row["streak_day"] or 0) in STREAK_BONUS_TABLE)
        is_today = ds == today_str
        is_future = ds > today_str
        days.append(
            {
                "date": ds,
                "checked": checked,
                "points_granted": points_granted,
                "is_streak_bonus": is_streak_bonus,
                "is_today": is_today,
                "is_future": is_future,
            }
        )

    status = await get_checkin_status(user_id)
    current_streak = int(status.get("current_streak", 0))
    checked_in_today = bool(status.get("checked_in_today", False))
    next_streak_bonus = status.get("next_streak_bonus")

    # Reward the user would get if they checked in right now.
    next_streak = current_streak + (0 if checked_in_today else 1)
    today_reward_points = _compute_total_points(next_streak) if not checked_in_today else 0

    days_to_next_bonus: Optional[int] = None
    if isinstance(next_streak_bonus, int):
        effective = current_streak if checked_in_today else current_streak
        days_to_next_bonus = max(0, next_streak_bonus - effective)

    return {
        "month": f"{year:04d}-{month:02d}",
        "today": today_str,
        "days": days,
        "current_streak": current_streak,
        "checked_in_today": checked_in_today,
        "today_reward_points": today_reward_points,
        "next_streak_bonus": next_streak_bonus,
        "days_to_next_bonus": days_to_next_bonus,
    }
