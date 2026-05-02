"""Study planner — auto-fills the daily learning queue.

The user has two pools of vocabulary:

1. ``user_words`` — personal lookup history / manually-added words.
2. ``word_book_entries`` for the active plan's book — already provisioned into
   ``user_study_cards`` at plan-creation time (see study.py:_provision_cards_for_plan).

When the daily queue is short of the user's quota (``users.daily_quota`` or the
plan's ``words_per_day``, whichever is smaller), this module promotes
``user_words`` rows into fresh ``user_study_cards`` rows attached to the active
plan, so they immediately appear in today's queue.

Cards are only inserted for words that:
  - exist in ``user_words`` for this user;
  - do not already have a ``user_study_cards`` row under the active plan, OR
    have one with ``status=0`` and ``last_reviewed_at IS NULL`` (untouched);
  - are ordered by ``user_words.created_at`` ascending (oldest first).

Returns the number of cards newly inserted.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Optional

from database import get_db

logger = logging.getLogger(__name__)


_DEFAULT_QUOTA = 20


async def _resolve_quota(db, user_id: int, fallback: int) -> int:
    async with db.execute(
        "SELECT daily_quota FROM users WHERE id = ?", (user_id,)
    ) as cur:
        row = await cur.fetchone()
    if row and row["daily_quota"] is not None:
        return max(1, int(row["daily_quota"]))
    return max(1, fallback)


async def get_daily_quota(user_id: int) -> int:
    """Public read of the user's daily quota (defaults to 20)."""
    async with get_db() as db:
        return await _resolve_quota(db, user_id, _DEFAULT_QUOTA)


async def set_daily_quota(user_id: int, quota: int) -> int:
    """Persist a new daily quota (clamped to [1, 500]). Returns the saved value."""
    quota = max(1, min(int(quota), 500))
    async with get_db() as db:
        await db.execute(
            "UPDATE users SET daily_quota = ? WHERE id = ?",
            (quota, user_id),
        )
        await db.commit()
    return quota


async def ensure_today_plan(user_id: int, daily_quota: Optional[int] = None) -> int:
    """Top up today's new-card pool to ``daily_quota`` cards.

    Returns the number of cards newly attached to the active plan. Returns 0 if
    the user has no active plan or already has enough untouched cards.
    """
    today = date.today().isoformat()  # noqa: F841 — kept for future plan_date use

    async with get_db() as db:
        # Resolve target quota.
        quota = daily_quota if daily_quota is not None else (
            await _resolve_quota(db, user_id, _DEFAULT_QUOTA)
        )

        # Find the active plan; without one the planner has nowhere to attach.
        async with db.execute(
            """
            SELECT id, book_id, words_per_day
            FROM user_study_plans
            WHERE user_id = ? AND is_active = 1
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (user_id,),
        ) as cur:
            plan_row = await cur.fetchone()
        if not plan_row:
            return 0

        plan_id = int(plan_row["id"])
        book_id = int(plan_row["book_id"])
        plan_quota = int(plan_row["words_per_day"] or 0)
        # Use the smaller of users.daily_quota and plan.words_per_day so the
        # plan's design isn't bypassed.
        if plan_quota > 0:
            quota = min(quota, plan_quota)

        # Count untouched new cards already on this plan — these will fill
        # today's queue first, so we only need to top up the difference.
        async with db.execute(
            """
            SELECT COUNT(*) AS c FROM user_study_cards
            WHERE user_id = ? AND plan_id = ?
              AND status = 0 AND last_reviewed_at IS NULL
            """,
            (user_id, plan_id),
        ) as cur:
            row = await cur.fetchone()
        already = int(row["c"] or 0) if row else 0
        needed = max(0, quota - already)
        if needed <= 0:
            return 0

        # Candidate words: user_words rows that don't yet have a card row for
        # this user/plan (or only have a placeholder status=0 untouched row,
        # which already counts above). Oldest first so we promote the words
        # the user added longest ago.
        async with db.execute(
            """
            SELECT uw.word
            FROM user_words uw
            WHERE uw.user_id = ?
              AND NOT EXISTS (
                SELECT 1 FROM user_study_cards usc
                WHERE usc.user_id = uw.user_id
                  AND usc.plan_id = ?
                  AND usc.word = uw.word
              )
            ORDER BY uw.created_at ASC, uw.id ASC
            LIMIT ?
            """,
            (user_id, plan_id, needed),
        ) as cur:
            candidates = [r["word"] for r in await cur.fetchall()]

        if not candidates:
            return 0

        inserted = 0
        for word in candidates:
            try:
                await db.execute(
                    """
                    INSERT INTO user_study_cards
                        (user_id, plan_id, book_id, word, status, ease_factor,
                         interval_days, repetitions, lapses, scheduled_day)
                    VALUES (?, ?, ?, ?, 0, 2.5, 0, 0, 0, 0)
                    """,
                    (user_id, plan_id, book_id, word),
                )
                inserted += 1
            except Exception as exc:
                # UNIQUE(user_id, plan_id, word) may collide with provisioned
                # rows; just skip and continue.
                logger.debug("ensure_today_plan insert skipped %r: %s", word, exc)
                continue

        await db.commit()
        return inserted
