"""Helper for incrementing user_daily_stats counters and triggering task auto-claim.

All operations are best-effort: callers should not let stat-tracking failures
break their main request.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    _SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover
    _SHANGHAI_TZ = timezone(timedelta(hours=8))

from database import get_db

logger = logging.getLogger(__name__)

_VALID_KEYS = {
    "study_completed",
    "lookup_count",
    "article_generated",
    "article_read",
    "master_count",
}


def _today_shanghai() -> str:
    return datetime.now(_SHANGHAI_TZ).date().isoformat()


async def incr_stat(user_id: int, key: str, by: int = 1) -> None:
    """UPSERT user_daily_stats[user_id, today][key] += by, then auto-claim."""
    if key not in _VALID_KEYS:
        raise ValueError(f"未知 daily-stat key: {key}")
    today = _today_shanghai()
    try:
        async with get_db() as db:
            # UPSERT — relies on UNIQUE(user_id, stat_date) from migration v6.
            await db.execute(
                f"""
                INSERT INTO user_daily_stats (user_id, stat_date, {key})
                VALUES (?, ?, ?)
                ON CONFLICT(user_id, stat_date) DO UPDATE SET
                  {key} = COALESCE({key}, 0) + excluded.{key}
                """,
                (user_id, today, by),
            )
            await db.commit()
    except Exception as exc:
        logger.warning("incr_stat user=%s key=%s by=%s failed: %s", user_id, key, by, exc)
        return

    # Best-effort auto-claim of any newly-eligible daily/weekly tasks.
    try:
        from services import tasks as tasks_service  # lazy to avoid circular imports
        await tasks_service.auto_check_and_claim(user_id)
    except Exception as exc:
        logger.warning("auto_check_and_claim after incr_stat failed user=%s: %s", user_id, exc)


async def already_incremented_today(user_id: int, key: str) -> bool:
    """Used by article-read tracking to enforce idempotence per day."""
    if key not in _VALID_KEYS:
        return False
    today = _today_shanghai()
    async with get_db() as db:
        async with db.execute(
            f"SELECT {key} FROM user_daily_stats WHERE user_id = ? AND stat_date = ?",
            (user_id, today),
        ) as cur:
            row = await cur.fetchone()
    return bool(row and (row[key] or 0) > 0)
