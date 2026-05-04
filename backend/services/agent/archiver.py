"""Cold storage archival for ``user_study_events``.

The hot table grows unbounded — every flip / rate / lookup / today_prepare
emits a row, and the per-user-per-date index gets gnarly past a quarter.
``user_study_events_archive`` is the cold mirror created in schema v12; this
module is the function that actually moves rows.

The scheduler fires :func:`archive_old_events` once on the 1st of every
month at 03:00 Asia/Shanghai (see :mod:`services.agent.scheduler`). Anything
older than the cutoff is copied verbatim into the archive (with a fresh
``archived_at`` stamp) and then deleted from the hot table — wrapped in a
single transaction so we never half-archive.
"""
from __future__ import annotations

import logging

from database import get_db

logger = logging.getLogger(__name__)


async def archive_old_events(days: int = 90) -> int:
    """Move ``user_study_events`` rows older than ``days`` to the archive.

    Returns the number of rows archived. ``0`` is a normal outcome — the
    table is just younger than the cutoff.

    Best-effort: any DB error is logged and swallowed. The next monthly
    tick will retry.
    """
    if days < 0:
        logger.warning("archive_old_events: refusing negative days=%d", days)
        return 0

    cutoff_expr = f"datetime('now', '-{int(days)} days')"
    moved = 0
    try:
        async with get_db() as db:
            await db.execute("BEGIN")
            try:
                await db.execute(
                    f"""
                    INSERT INTO user_study_events_archive
                        (user_id, plan_date, word, event_type,
                         response_ms, payload, created_at)
                    SELECT user_id, plan_date, word, event_type,
                           response_ms, payload, created_at
                    FROM user_study_events
                    WHERE created_at < {cutoff_expr}
                    """
                )
                cur = await db.execute(
                    f"DELETE FROM user_study_events "
                    f"WHERE created_at < {cutoff_expr}"
                )
                moved = cur.rowcount or 0
                await db.commit()
            except Exception:
                await db.rollback()
                raise
    except Exception:  # pragma: no cover - logged for ops, never raises
        logger.exception("archive_old_events failed days=%d", days)
        return 0

    if moved:
        logger.info(
            "archive_old_events moved %d row(s) older than %d day(s)",
            moved,
            days,
        )
    return moved


__all__ = ["archive_old_events"]
