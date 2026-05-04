"""ReviewPicker sub-agent.

Selects which review-due cards to surface today.

* Phase-1 (default): SM-2 due-date order — cards in status IN (1,2) whose
  ``next_due_date`` has arrived, sorted by oldest due first.
* Phase-3 (when ``profile.extras['phase3_enabled']`` is True): scored
  blend of lapses, days-overdue, last response time, and recent rating
  average — pick top ``target`` by score.

Both paths populate a human-readable ``picked_reason`` so the orchestrator
can persist it into ``agent_daily_words.picked_reason``.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from database import get_db
from services.agent.types import ProfileSnapshot, ReviewPick

logger = logging.getLogger(__name__)

try:
    from zoneinfo import ZoneInfo

    _SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover
    _SHANGHAI_TZ = timezone(timedelta(hours=8))


def _today_iso() -> str:
    return datetime.now(_SHANGHAI_TZ).date().isoformat()


def _days_overdue(next_due_date: Optional[str], today: str) -> int:
    if not next_due_date:
        return 0
    try:
        d_due = datetime.strptime(next_due_date[:10], "%Y-%m-%d").date()
        d_today = datetime.strptime(today, "%Y-%m-%d").date()
    except ValueError:
        return 0
    delta = (d_today - d_due).days
    return max(0, delta)


async def _last_response_ms_for_words(user_id: int, words: list[str]) -> dict[str, int]:
    """Return {word: last response_ms} for the given words; missing words omitted."""
    if not words:
        return {}
    out: dict[str, int] = {}
    placeholders = ",".join(["?"] * len(words))
    async with get_db() as db:
        async with db.execute(
            f"""
            SELECT word, response_ms FROM user_study_events
            WHERE user_id = ?
              AND word IN ({placeholders})
              AND response_ms IS NOT NULL
            ORDER BY created_at DESC
            """,
            (user_id, *words),
        ) as cur:
            async for row in cur:
                w = row["word"]
                if w not in out:
                    out[w] = int(row["response_ms"])
    return out


async def _recent_rating_avg(user_id: int, words: list[str]) -> dict[str, float]:
    """Return {word: average rating (0..2)} over last 5 ratings per word."""
    if not words:
        return {}
    out: dict[str, float] = {}
    async with get_db() as db:
        for w in words:
            async with db.execute(
                """
                SELECT event_type FROM user_study_events
                WHERE user_id = ?
                  AND word = ?
                  AND event_type IN ('rate_0','rate_1','rate_2')
                ORDER BY created_at DESC
                LIMIT 5
                """,
                (user_id, w),
            ) as cur:
                rows = await cur.fetchall()
            if rows:
                vals = []
                for row in rows:
                    try:
                        vals.append(int(row["event_type"].split("_", 1)[1]))
                    except (ValueError, IndexError):
                        continue
                if vals:
                    out[w] = sum(vals) / len(vals)
    return out


async def pick(user_id: int, profile: ProfileSnapshot, target: int) -> list[ReviewPick]:
    """Return up to ``target`` :class:`ReviewPick` rows."""
    if target <= 0:
        return []

    today = _today_iso()
    phase3 = bool((profile.extras or {}).get("phase3_enabled"))

    async with get_db() as db:
        if not phase3:
            # Phase-1: simple SM-2 next_due_date order.
            async with db.execute(
                """
                SELECT id, word, next_due_date, lapses, repetitions, last_rating
                FROM user_study_cards
                WHERE user_id = ?
                  AND status IN (1, 2)
                  AND next_due_date IS NOT NULL
                  AND next_due_date <= ?
                ORDER BY next_due_date ASC, lapses DESC, id ASC
                LIMIT ?
                """,
                (user_id, today, target),
            ) as cur:
                rows = await cur.fetchall()

            picks: list[ReviewPick] = []
            for row in rows:
                d_over = _days_overdue(row["next_due_date"], today)
                reason = f"lapses={int(row['lapses'] or 0)},due={'today' if d_over == 0 else f'{d_over}d_overdue'}"
                picks.append(
                    ReviewPick(
                        word=row["word"],
                        word_id=int(row["id"]),
                        next_due_date=row["next_due_date"],
                        lapses=int(row["lapses"] or 0),
                        repetitions=int(row["repetitions"] or 0),
                        days_overdue=d_over,
                        picked_reason=reason,
                    )
                )
            return picks

        # Phase-3: load a wider candidate pool, score, take top N.
        candidate_pool = max(target * 4, 50)
        async with db.execute(
            """
            SELECT id, word, next_due_date, lapses, repetitions, last_rating
            FROM user_study_cards
            WHERE user_id = ?
              AND status IN (1, 2)
              AND next_due_date IS NOT NULL
              AND next_due_date <= ?
            ORDER BY next_due_date ASC
            LIMIT ?
            """,
            (user_id, today, candidate_pool),
        ) as cur:
            rows = await cur.fetchall()

    if not rows:
        return []

    words = [row["word"] for row in rows]
    last_rms = await _last_response_ms_for_words(user_id, words)
    recent_ratings = await _recent_rating_avg(user_id, words)

    scored: list[ReviewPick] = []
    for row in rows:
        word = row["word"]
        lapses = int(row["lapses"] or 0)
        d_over = _days_overdue(row["next_due_date"], today)
        last_rms_v = last_rms.get(word)
        rating_avg = recent_ratings.get(word)

        # Normalize each component to ~0..1.
        lapses_norm = min(1.0, lapses / 5.0)
        overdue_norm = min(1.0, d_over / 7.0)
        rms_norm = 0.5
        if last_rms_v is not None:
            rms_norm = min(1.0, last_rms_v / 5000.0)
        rating_pen = 0.5
        if rating_avg is not None:
            rating_pen = max(0.0, 1.0 - (rating_avg / 2.0))

        score = (
            0.40 * lapses_norm
            + 0.30 * overdue_norm
            + 0.20 * rms_norm
            + 0.10 * rating_pen
        )

        reason_parts = [f"lapses={lapses}"]
        if d_over > 0:
            reason_parts.append(f"overdue={d_over}d")
        else:
            reason_parts.append("due=today")
        if rating_avg is not None:
            reason_parts.append(f"rating_avg={rating_avg:.1f}")
        scored.append(
            ReviewPick(
                word=word,
                word_id=int(row["id"]),
                next_due_date=row["next_due_date"],
                lapses=lapses,
                repetitions=int(row["repetitions"] or 0),
                days_overdue=d_over,
                last_response_ms=last_rms_v,
                recent_rating_avg=rating_avg,
                score=round(score, 4),
                picked_reason=",".join(reason_parts),
            )
        )

    scored.sort(key=lambda p: p.score, reverse=True)
    return scored[:target]


async def has_due_cards(user_id: int) -> bool:
    """Return True if the user has at least 1 SRS-due card right now."""
    today = _today_iso()
    try:
        async with get_db() as db:
            async with db.execute(
                """
                SELECT 1 FROM user_study_cards
                WHERE user_id = ?
                  AND status IN (1, 2)
                  AND next_due_date IS NOT NULL
                  AND next_due_date <= ?
                LIMIT 1
                """,
                (user_id, today),
            ) as cur:
                row = await cur.fetchone()
        return row is not None
    except Exception:
        logger.exception("has_due_cards failed for user=%s", user_id)
        return False


__all__ = ["pick", "has_due_cards"]
