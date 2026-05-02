"""Referral service — invite-code generation and reward bookkeeping.

Each user has at most one ``invite_code`` (8-char uppercase alphanumeric,
ambiguous characters removed). The code is generated lazily on first request.

When a new user registers with someone else's code:
- ``users.referred_by`` records the inviter.
- Both the new user and the inviter receive ``REFERRAL_DAYS`` (7) days of
  membership via :func:`services.membership.grant_days` with ``source='referral'``.
- A row is appended to ``referral_log`` for stats / audit.
- The 7-day trial is **not** granted to the new user (caller decides).
"""

from __future__ import annotations

import logging
import secrets
from typing import Optional

from database import get_db

logger = logging.getLogger(__name__)


REFERRAL_DAYS = 7
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # 去除 0/O/1/I/L 等易混字符
_CODE_LEN = 8
_MAX_GEN_ATTEMPTS = 8


def _random_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LEN))


async def get_or_create_invite_code(user_id: int) -> str:
    """Return the user's invite code, generating one on first call."""
    async with get_db() as db:
        async with db.execute(
            "SELECT invite_code FROM users WHERE id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            raise ValueError(f"用户不存在: {user_id}")
        existing = (row["invite_code"] or "").strip()
        if existing:
            return existing

        for _ in range(_MAX_GEN_ATTEMPTS):
            code = _random_code()
            try:
                cur = await db.execute(
                    "UPDATE users SET invite_code = ? "
                    "WHERE id = ? AND (invite_code IS NULL OR invite_code = '')",
                    (code, user_id),
                )
                await db.commit()
                if cur.rowcount > 0:
                    return code
                # Already filled by a concurrent caller — re-read.
                async with db.execute(
                    "SELECT invite_code FROM users WHERE id = ?", (user_id,)
                ) as cur2:
                    row2 = await cur2.fetchone()
                if row2 and (row2["invite_code"] or "").strip():
                    return row2["invite_code"]
            except Exception as exc:
                # UNIQUE INDEX collision — try another code.
                logger.warning("invite_code collision for user=%s: %s", user_id, exc)
                continue

    raise RuntimeError("无法生成唯一邀请码，请重试")


async def apply_invite_code(new_user_id: int, code: str) -> dict:
    """Apply ``code`` for ``new_user_id``. Grants ``REFERRAL_DAYS`` days to both sides.

    Raises ``ValueError`` for any business-rule violation (unknown code,
    self-referral, already referred). The caller decides how to surface the
    failure to the registering user.
    """
    code = (code or "").strip().upper()
    if len(code) < 4 or len(code) > 16:
        raise ValueError("邀请码格式无效")

    async with get_db() as db:
        async with db.execute(
            "SELECT id FROM users WHERE invite_code = ? AND deleted_at IS NULL",
            (code,),
        ) as cur:
            inviter_row = await cur.fetchone()
        if not inviter_row:
            raise ValueError("邀请码不存在")

        inviter_id = int(inviter_row["id"])
        if inviter_id == int(new_user_id):
            raise ValueError("不能使用自己的邀请码")

        async with db.execute(
            "SELECT referred_by FROM users WHERE id = ?", (new_user_id,)
        ) as cur:
            new_row = await cur.fetchone()
        if new_row is None:
            raise ValueError("新用户不存在")
        if new_row["referred_by"] is not None:
            raise ValueError("该账号已绑定邀请关系")

        await db.execute(
            "UPDATE users SET referred_by = ? WHERE id = ? AND referred_by IS NULL",
            (inviter_id, new_user_id),
        )
        await db.commit()

    # Grant membership days outside the connection above so grant_days can
    # manage its own transaction.
    from services import membership
    await membership.grant_days(new_user_id, REFERRAL_DAYS, "referral", ref_id=str(inviter_id))
    await membership.grant_days(inviter_id, REFERRAL_DAYS, "referral", ref_id=str(new_user_id))

    # Append referral_log rows (one per side) for audit / stats.
    async with get_db() as db:
        await db.execute(
            "INSERT INTO referral_log (inviter_id, invitee_id, days_granted) VALUES (?, ?, ?)",
            (inviter_id, new_user_id, REFERRAL_DAYS),
        )
        await db.commit()

    logger.info(
        "apply_invite_code inviter=%s new_user=%s code=%s days=%s",
        inviter_id, new_user_id, code, REFERRAL_DAYS,
    )
    return {"inviter_id": inviter_id, "days_granted": REFERRAL_DAYS}


async def get_referral_stats(user_id: int) -> dict:
    """Return aggregate referral stats for the user.

    Shape: {"referral_count": int, "total_days_granted": int, "referrals": [
              {"username": str, "created_at": str}, ... up to 20 most recent]}
    """
    async with get_db() as db:
        async with db.execute(
            "SELECT username, created_at FROM users "
            "WHERE referred_by = ? AND deleted_at IS NULL "
            "ORDER BY created_at DESC LIMIT 20",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()

        async with db.execute(
            "SELECT COUNT(*) AS c FROM users "
            "WHERE referred_by = ? AND deleted_at IS NULL",
            (user_id,),
        ) as cur:
            count_row = await cur.fetchone()

        async with db.execute(
            "SELECT COALESCE(SUM(days_granted), 0) AS total FROM referral_log "
            "WHERE inviter_id = ?",
            (user_id,),
        ) as cur:
            total_row = await cur.fetchone()

    referrals = [
        {"username": row["username"], "created_at": row["created_at"]}
        for row in rows
    ]
    return {
        "referral_count": int(count_row["c"]) if count_row else 0,
        "total_days_granted": int(total_row["total"]) if total_row else 0,
        "referrals": referrals,
    }
