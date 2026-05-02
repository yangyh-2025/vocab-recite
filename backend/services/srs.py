"""Spaced Repetition System (Ebbinghaus / SM-2 inspired) for 背单词.

Each `user_study_cards` row stores:
    status         : 0=new, 1=learning, 2=review, 3=mastered
    ease_factor    : starts at 2.5, modulated by ratings
    interval_days  : days until next review (0 means due today)
    repetitions    : consecutive successful reviews (rating>=1)
    lapses         : count of "不会" ratings
    next_due_date  : YYYY-MM-DD; cards with date <= today are due
    scheduled_day  : 1-based day index when this new card was first scheduled

Ratings convention (matches the UI):
    0 = 不会     (forgot)
    1 = 模糊     (hard / partial)
    2 = 认识     (good / known)

`compute_next_state` is pure: given current state + rating, returns the new
state. The router persists the result.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional


# Initial intervals (days) for the very first reviews.
_FIRST_INTERVAL = 1
_SECOND_INTERVAL = 3
_MIN_EASE = 1.3
_MAX_EASE = 3.5
_MASTERY_THRESHOLD_DAYS = 21  # interval >= 21 days -> mastered


@dataclass
class CardState:
    status: int = 0
    ease_factor: float = 2.5
    interval_days: int = 0
    repetitions: int = 0
    lapses: int = 0
    last_rating: Optional[int] = None
    next_due_date: Optional[str] = None
    last_reviewed_at: Optional[str] = None


def today_iso(now: Optional[datetime] = None) -> str:
    now = now or datetime.now(timezone.utc)
    return now.date().isoformat()


def add_days(date_str: str, days: int) -> str:
    d = date.fromisoformat(date_str)
    return (d + timedelta(days=days)).isoformat()


def compute_next_state(state: CardState, rating: int, now: Optional[datetime] = None) -> CardState:
    """Apply SM-2 update for the given rating.

    rating:
        0 = 不会  -> reset repetitions, lapses+1, ease decreases, due tomorrow
        1 = 模糊  -> keep repetitions, ease slight decrease, short interval
        2 = 认识  -> repetitions+1, ease slight increase, geometric interval
    """
    if rating not in (0, 1, 2):
        raise ValueError(f"invalid rating: {rating}")

    # Frozen mastered cards (e.g. the "delete" -> mastered_manual path) carry
    # interval_days >= 9999. Any further review attempts are no-ops so the user
    # cannot accidentally revive a card they removed from their study set.
    if state.status == 3 and state.interval_days >= 9999:
        return state

    now = now or datetime.now(timezone.utc)
    today = now.date().isoformat()
    new_state = CardState(
        status=state.status,
        ease_factor=state.ease_factor,
        interval_days=state.interval_days,
        repetitions=state.repetitions,
        lapses=state.lapses,
        last_rating=rating,
        next_due_date=state.next_due_date,
        last_reviewed_at=now.isoformat(),
    )

    if rating == 0:
        # Forgot — reset to learning, schedule for tomorrow.
        new_state.repetitions = 0
        new_state.lapses = state.lapses + 1
        new_state.ease_factor = max(_MIN_EASE, state.ease_factor - 0.20)
        new_state.interval_days = _FIRST_INTERVAL
        new_state.status = 1
    elif rating == 1:
        # Hard — keep repetitions, ease drops a little, shorter interval.
        if state.repetitions == 0:
            new_state.interval_days = _FIRST_INTERVAL
        else:
            # 1.2x previous interval, capped at 6 days for hard.
            new_state.interval_days = min(6, max(1, int(round(state.interval_days * 1.2))))
        new_state.ease_factor = max(_MIN_EASE, state.ease_factor - 0.15)
        new_state.repetitions = state.repetitions  # unchanged
        new_state.status = 2 if state.repetitions >= 1 else 1
    else:
        # Known — geometric growth.
        new_repetitions = state.repetitions + 1
        if new_repetitions == 1:
            interval = _FIRST_INTERVAL
        elif new_repetitions == 2:
            interval = _SECOND_INTERVAL
        else:
            interval = max(1, int(round(state.interval_days * state.ease_factor)))
        new_state.interval_days = interval
        new_state.ease_factor = min(_MAX_EASE, state.ease_factor + 0.10)
        new_state.repetitions = new_repetitions
        if interval >= _MASTERY_THRESHOLD_DAYS:
            new_state.status = 3  # mastered
        else:
            new_state.status = 2  # review

    new_state.next_due_date = add_days(today, new_state.interval_days)
    return new_state


def is_due(next_due_date: Optional[str], today: Optional[str] = None) -> bool:
    if not next_due_date:
        return True
    today = today or today_iso()
    return next_due_date <= today
