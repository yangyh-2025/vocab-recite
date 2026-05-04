"""BudgetGuard — platform + per-user spend cap and 7-day circuit breaker.

Reads / writes:
* ``agent_daily_budget``  (one row per ``stat_date``)
* ``agent_user_budget``   (one row per (``user_id``, ``stat_date``))
* ``agent_user_circuit``  (one row per ``user_id``)

PRO users get 2× the per-user daily limits. Limits can be overridden via
environment variables:

* ``AGENT_LLM_DAILY_LIMIT``       — platform LLM tokens / day
* ``AGENT_TTS_DAILY_LIMIT``       — platform TTS chars / day
* ``AGENT_USER_LLM_DAILY_LIMIT``  — per-user LLM tokens / day (regular)
* ``AGENT_USER_TTS_DAILY_LIMIT``  — per-user TTS chars / day (regular)

Circuit breaker: 7 failures within a rolling 7-day window trip a 24-hour
block. The window length is intentionally longer than the block duration
so that sporadic flakiness still accumulates toward the threshold without
permanently locking the user out.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from database import get_db
from services.agent.types import BudgetVerdict

logger = logging.getLogger(__name__)

# Spec §2.1 defaults.
_PLATFORM_LLM_DEFAULT = 5_000_000
_PLATFORM_TTS_DEFAULT = 2_000_000
_USER_LLM_DEFAULT = 20_000
_USER_TTS_DEFAULT = 8_000

_CIRCUIT_FAIL_THRESHOLD = 7
_CIRCUIT_FAIL_WINDOW_HOURS = 24 * 7  # 168h — 7 failures within 7 days trip the breaker
_CIRCUIT_BLOCK_HOURS = 24


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return default


def _platform_limits() -> tuple[int, int]:
    return (
        _env_int("AGENT_LLM_DAILY_LIMIT", _PLATFORM_LLM_DEFAULT),
        _env_int("AGENT_TTS_DAILY_LIMIT", _PLATFORM_TTS_DEFAULT),
    )


def _user_limits(is_pro: bool) -> tuple[int, int]:
    base_llm = _env_int("AGENT_USER_LLM_DAILY_LIMIT", _USER_LLM_DEFAULT)
    base_tts = _env_int("AGENT_USER_TTS_DAILY_LIMIT", _USER_TTS_DEFAULT)
    if is_pro:
        return base_llm * 2, base_tts * 2
    return base_llm, base_tts


def _now_utc_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _now_utc_iso() -> str:
    return _now_utc_naive().strftime("%Y-%m-%d %H:%M:%S")


def _parse_dt(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(ts[: len(fmt) + 6 if "%f" in fmt else len(fmt)], fmt)
        except (ValueError, TypeError):
            continue
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except (ValueError, TypeError):
        return None


async def _user_is_pro(db, user_id: int) -> bool:
    async with db.execute(
        "SELECT member_until FROM users WHERE id = ?",
        (user_id,),
    ) as cur:
        row = await cur.fetchone()
    if not row or row["member_until"] is None:
        return False
    member_until = _parse_dt(row["member_until"])
    if member_until is None:
        return False
    return member_until > _now_utc_naive()


async def preflight(user_id: int, plan_date: str) -> BudgetVerdict:
    """Check whether the user's job may proceed today."""
    plat_llm_limit, plat_tts_limit = _platform_limits()

    async with get_db() as db:
        is_pro = await _user_is_pro(db, user_id)
        u_llm_limit, u_tts_limit = _user_limits(is_pro)

        # Circuit breaker first.
        async with db.execute(
            "SELECT blocked_until FROM agent_user_circuit WHERE user_id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        if row and row["blocked_until"]:
            blocked_until = _parse_dt(row["blocked_until"])
            if blocked_until and blocked_until > _now_utc_naive():
                return BudgetVerdict(
                    allow=False,
                    block_reason="circuit_open",
                    blocked_until=row["blocked_until"],
                    platform_llm_remaining=0,
                    platform_tts_remaining=0,
                    user_llm_remaining=0,
                    user_tts_remaining=0,
                )

        # Platform-wide gauge.
        async with db.execute(
            "SELECT llm_tokens, tts_chars, llm_limit, tts_limit "
            "FROM agent_daily_budget WHERE stat_date = ?",
            (plan_date,),
        ) as cur:
            plat = await cur.fetchone()
        plat_llm_used = int(plat["llm_tokens"] or 0) if plat else 0
        plat_tts_used = int(plat["tts_chars"] or 0) if plat else 0
        if plat and plat["llm_limit"]:
            plat_llm_limit = int(plat["llm_limit"])
        if plat and plat["tts_limit"]:
            plat_tts_limit = int(plat["tts_limit"])

        plat_llm_remaining = max(0, plat_llm_limit - plat_llm_used)
        plat_tts_remaining = max(0, plat_tts_limit - plat_tts_used)

        # Per-user gauge.
        async with db.execute(
            "SELECT llm_tokens, tts_chars FROM agent_user_budget "
            "WHERE user_id = ? AND stat_date = ?",
            (user_id, plan_date),
        ) as cur:
            urow = await cur.fetchone()
        u_llm_used = int(urow["llm_tokens"] or 0) if urow else 0
        u_tts_used = int(urow["tts_chars"] or 0) if urow else 0

        u_llm_remaining = max(0, u_llm_limit - u_llm_used)
        u_tts_remaining = max(0, u_tts_limit - u_tts_used)

    block_reason: Optional[str] = None
    if plat_llm_remaining <= 0:
        block_reason = "platform_llm"
    elif plat_tts_remaining <= 0:
        block_reason = "platform_tts"
    elif u_llm_remaining <= 0:
        block_reason = "user_llm"
    elif u_tts_remaining <= 0:
        block_reason = "user_tts"

    return BudgetVerdict(
        allow=block_reason is None,
        block_reason=block_reason,
        blocked_until=None,
        platform_llm_remaining=plat_llm_remaining,
        platform_tts_remaining=plat_tts_remaining,
        user_llm_remaining=u_llm_remaining,
        user_tts_remaining=u_tts_remaining,
    )


async def commit(
    user_id: int, plan_date: str, llm_tokens: int, tts_chars: int
) -> None:
    """Persist usage deltas and reset the user's circuit on success."""
    llm_tokens = max(0, int(llm_tokens or 0))
    tts_chars = max(0, int(tts_chars or 0))
    now_iso = _now_utc_iso()

    async with get_db() as db:
        await db.execute(
            "INSERT OR IGNORE INTO agent_daily_budget (stat_date) VALUES (?)",
            (plan_date,),
        )
        await db.execute(
            "UPDATE agent_daily_budget SET "
            "llm_tokens = llm_tokens + ?, "
            "tts_chars = tts_chars + ?, "
            "run_count = run_count + 1, "
            "updated_at = ? "
            "WHERE stat_date = ?",
            (llm_tokens, tts_chars, now_iso, plan_date),
        )

        await db.execute(
            "INSERT OR IGNORE INTO agent_user_budget "
            "(user_id, stat_date) VALUES (?, ?)",
            (user_id, plan_date),
        )
        await db.execute(
            "UPDATE agent_user_budget SET "
            "llm_tokens = llm_tokens + ?, "
            "tts_chars = tts_chars + ?, "
            "run_count = run_count + 1 "
            "WHERE user_id = ? AND stat_date = ?",
            (llm_tokens, tts_chars, user_id, plan_date),
        )

        # Reset circuit on success.
        await db.execute(
            "INSERT OR IGNORE INTO agent_user_circuit (user_id) VALUES (?)",
            (user_id,),
        )
        await db.execute(
            "UPDATE agent_user_circuit SET "
            "fail_count = 0, "
            "last_success_at = ?, "
            "blocked_until = NULL "
            "WHERE user_id = ?",
            (now_iso, user_id),
        )
        await db.commit()


async def record_failure(user_id: int, error: str) -> None:
    """Increment circuit fail_count; trip block at 7 fails / 7d (block lasts 24h)."""
    now = _now_utc_naive()
    now_iso = now.strftime("%Y-%m-%d %H:%M:%S")
    window_start = (now - timedelta(hours=_CIRCUIT_FAIL_WINDOW_HOURS)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    async with get_db() as db:
        await db.execute(
            "INSERT OR IGNORE INTO agent_user_circuit (user_id) VALUES (?)",
            (user_id,),
        )

        # Read the existing failure timestamp; if older than the window, reset.
        async with db.execute(
            "SELECT fail_count, last_fail_at FROM agent_user_circuit WHERE user_id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        prev_count = int(row["fail_count"] or 0) if row else 0
        last_fail_at = row["last_fail_at"] if row else None

        last_fail_dt = _parse_dt(last_fail_at) if last_fail_at else None
        if last_fail_dt is None or last_fail_dt < (now - timedelta(hours=_CIRCUIT_FAIL_WINDOW_HOURS)):
            new_count = 1
        else:
            new_count = prev_count + 1

        if new_count >= _CIRCUIT_FAIL_THRESHOLD:
            blocked_until = (now + timedelta(hours=_CIRCUIT_BLOCK_HOURS)).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            await db.execute(
                "UPDATE agent_user_circuit SET "
                "fail_count = ?, last_fail_at = ?, blocked_until = ? "
                "WHERE user_id = ?",
                (new_count, now_iso, blocked_until, user_id),
            )
            logger.warning(
                "BudgetGuard: circuit OPEN for user=%s blocked_until=%s (last error: %s)",
                user_id,
                blocked_until,
                error,
            )
        else:
            await db.execute(
                "UPDATE agent_user_circuit SET "
                "fail_count = ?, last_fail_at = ? "
                "WHERE user_id = ?",
                (new_count, now_iso, user_id),
            )
        # Silence unused-var warning — also gives the windowed reset query
        # something to lean on if we ever need to clean stale rows.
        _ = window_start

        await db.commit()


async def reset_circuit(user_id: int) -> None:
    """Manually clear the circuit for a user (admin override)."""
    async with get_db() as db:
        await db.execute(
            "INSERT OR IGNORE INTO agent_user_circuit (user_id) VALUES (?)",
            (user_id,),
        )
        await db.execute(
            "UPDATE agent_user_circuit SET fail_count = 0, blocked_until = NULL "
            "WHERE user_id = ?",
            (user_id,),
        )
        await db.commit()


__all__ = ["preflight", "commit", "record_failure", "reset_circuit"]
