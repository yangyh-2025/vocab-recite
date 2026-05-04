"""NewWordPromoter sub-agent.

Picks how many *new* (status=0) words to promote into today's plan, capped
by the user's ``user_study_plans.words_per_day`` budget minus whatever new
words have already been activated today.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from database import get_db
from services.agent.types import NewWordPick, ProfileSnapshot

logger = logging.getLogger(__name__)

try:
    from zoneinfo import ZoneInfo

    _SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover
    _SHANGHAI_TZ = timezone(timedelta(hours=8))


def _today_iso() -> str:
    return datetime.now(_SHANGHAI_TZ).date().isoformat()


async def promote(user_id: int, profile: ProfileSnapshot, target: int) -> list[NewWordPick]:
    """Return up to ``target`` new :class:`NewWordPick` rows."""
    if target <= 0:
        return []

    today = _today_iso()
    effective_target = target

    async with get_db() as db:
        # Find active plan (if any).
        async with db.execute(
            """
            SELECT id, words_per_day FROM user_study_plans
            WHERE user_id = ? AND is_active = 1
            ORDER BY id DESC
            LIMIT 1
            """,
            (user_id,),
        ) as cur:
            plan_row = await cur.fetchone()

        plan_id = None
        if plan_row is not None:
            plan_id = int(plan_row["id"])
            words_per_day = int(plan_row["words_per_day"] or 0)
            if words_per_day > 0:
                # Count how many new words are already active today
                # (status moved from 0 → 1 today).
                async with db.execute(
                    """
                    SELECT COUNT(*) AS c FROM user_study_cards
                    WHERE user_id = ?
                      AND plan_id = ?
                      AND status >= 1
                      AND DATE(last_reviewed_at) = ?
                    """,
                    (user_id, plan_id, today),
                ) as cur:
                    crow = await cur.fetchone()
                already_active = int(crow["c"] or 0) if crow else 0
                budget = max(0, words_per_day - already_active)
                effective_target = min(target, budget)

        if effective_target <= 0:
            return []

        # Pull status=0 cards in scheduled order.
        params: tuple
        if plan_id is not None:
            sql = """
                SELECT id, word, scheduled_day FROM user_study_cards
                WHERE user_id = ? AND plan_id = ? AND status = 0
                ORDER BY scheduled_day ASC, id ASC
                LIMIT ?
            """
            params = (user_id, plan_id, effective_target)
        else:
            sql = """
                SELECT id, word, scheduled_day FROM user_study_cards
                WHERE user_id = ? AND status = 0
                ORDER BY scheduled_day ASC, id ASC
                LIMIT ?
            """
            params = (user_id, effective_target)

        async with db.execute(sql, params) as cur:
            rows = await cur.fetchall()

    picks: list[NewWordPick] = []
    for row in rows:
        scheduled = row["scheduled_day"]
        reason = f"plan_day_{int(scheduled)}" if scheduled is not None else "plan_unscheduled"
        picks.append(
            NewWordPick(
                word=row["word"],
                word_id=int(row["id"]),
                picked_reason=reason,
            )
        )
    return picks


__all__ = ["promote"]
