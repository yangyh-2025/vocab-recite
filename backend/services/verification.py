"""6-digit email verification codes for register / reset / delete_account / rebind.

Codes are stored in the ``verification_codes`` table with a 5-minute TTL,
a 60-second resend cooldown per (email, purpose), and "only the newest code
is valid" semantics — issuing a new code marks all prior unused codes for
the same (email, purpose) as ``used = 1``.

Datetime convention: SQLite's ``CURRENT_TIMESTAMP`` and ``datetime('now')``
both yield naive-UTC ``'YYYY-MM-DD HH:MM:SS'`` strings, and the existing
schema's ``created_at`` columns rely on that.  We match it here so the
in-DB string comparisons used for expiry / cooldown checks line up with
``datetime('now')``.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from database import get_db
from services.auth import generate_numeric_code

logger = logging.getLogger(__name__)

PURPOSES = {"register", "reset", "delete_account", "rebind", "change_password"}

CODE_TTL_SECONDS = 5 * 60
RESEND_COOLDOWN_SECONDS = 60
_DT_FMT = "%Y-%m-%d %H:%M:%S"


def _now_utc() -> datetime:
    # Naive UTC to match SQLite's ``datetime('now')`` / ``CURRENT_TIMESTAMP``.
    return datetime.utcnow()


def _fmt(dt: datetime) -> str:
    return dt.strftime(_DT_FMT)


def _parse(raw: str) -> datetime:
    # SQLite may return either '%Y-%m-%d %H:%M:%S' (CURRENT_TIMESTAMP) or
    # ISO with a 'T' separator. Normalise both.
    raw = raw.strip()
    if "T" in raw:
        raw = raw.replace("T", " ")
    # Drop fractional seconds if present.
    if "." in raw:
        raw = raw.split(".", 1)[0]
    return datetime.strptime(raw, _DT_FMT)


def _validate(email: str, purpose: str) -> None:
    if purpose not in PURPOSES:
        raise ValueError(f"无效的验证用途: {purpose}")
    if not email or "@" not in email:
        raise ValueError("邮箱格式无效")


async def request_code(email: str, purpose: str, ip: str | None = None) -> None:
    """Generate a 6-digit code, store with 5-minute TTL, send via email_service.

    Enforces a 60-second resend cooldown per (email, purpose).  Older unused
    codes for the same (email, purpose) are invalidated so only the newest
    code is verifiable.
    """
    _validate(email, purpose)
    email = email.strip().lower()

    now = _now_utc()
    async with get_db() as db:
        # Cooldown: most-recent unused code for this (email, purpose).
        async with db.execute(
            "SELECT created_at FROM verification_codes "
            "WHERE identifier = ? AND purpose = ? AND used = 0 "
            "ORDER BY id DESC LIMIT 1",
            (email, purpose),
        ) as cur:
            row = await cur.fetchone()
        if row is not None:
            try:
                last_sent = _parse(row["created_at"])
            except (ValueError, TypeError):
                last_sent = None
            if last_sent is not None:
                elapsed = (now - last_sent).total_seconds()
                if 0 <= elapsed < RESEND_COOLDOWN_SECONDS:
                    seconds_left = int(RESEND_COOLDOWN_SECONDS - elapsed) or 1
                    raise RuntimeError(f"请等待{seconds_left}秒后再试")

        # Invalidate older codes so only the newest is valid.
        await db.execute(
            "UPDATE verification_codes SET used = 1 "
            "WHERE identifier = ? AND purpose = ? AND used = 0",
            (email, purpose),
        )

        code = generate_numeric_code(6)
        expires_at = _fmt(now + timedelta(seconds=CODE_TTL_SECONDS))
        created_at = _fmt(now)
        cursor = await db.execute(
            "INSERT INTO verification_codes "
            "(identifier, code, purpose, expires_at, used, created_at) "
            "VALUES (?, ?, ?, ?, 0, ?)",
            (email, code, purpose, expires_at, created_at),
        )
        new_id = cursor.lastrowid
        await db.commit()

    # Send email outside the DB transaction. On failure, void the code we
    # just wrote so it cannot be redeemed and so the cooldown clears.
    try:
        from services.email_service import send_verification_code  # type: ignore
    except ImportError:
        logger.warning(
            "services.email_service.send_verification_code not available — "
            "verification code generated but not delivered (id=%s, purpose=%s)",
            new_id,
            purpose,
        )
        return

    try:
        await send_verification_code(email, code, purpose, ip=ip)
    except Exception as exc:
        logger.error(
            "Failed to send verification email (id=%s, purpose=%s): %s",
            new_id,
            purpose,
            exc,
        )
        async with get_db() as db:
            await db.execute(
                "UPDATE verification_codes SET used = 1 WHERE id = ?",
                (new_id,),
            )
            await db.commit()
        raise RuntimeError("邮件发送失败，请稍后再试") from exc


async def verify_code(
    email: str, code: str, purpose: str, mark_used: bool = True
) -> bool:
    """Validate ``code`` against the newest unused, unexpired entry.

    When ``mark_used`` is True the row is atomically flipped to ``used = 1``
    via ``UPDATE ... WHERE id = ? AND used = 0`` and the function returns
    True only if exactly one row was updated (preventing race-condition
    double-redemption).
    """
    _validate(email, purpose)
    if not code:
        return False
    email = email.strip().lower()
    code = code.strip()
    now_str = _fmt(_now_utc())

    async with get_db() as db:
        async with db.execute(
            "SELECT id FROM verification_codes "
            "WHERE identifier = ? AND purpose = ? AND code = ? "
            "AND used = 0 AND expires_at > ? "
            "ORDER BY id DESC LIMIT 1",
            (email, purpose, code, now_str),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return False
        if not mark_used:
            return True
        cursor = await db.execute(
            "UPDATE verification_codes SET used = 1 "
            "WHERE id = ? AND used = 0",
            (row["id"],),
        )
        await db.commit()
        return cursor.rowcount == 1


async def peek_code_status(email: str, purpose: str) -> dict:
    """Diagnostic helper for routers/UX.

    Returns ``has_active_code`` (any unused, non-expired code exists),
    ``cooldown_seconds_left`` (0 if no recent send, else 60 - elapsed),
    and ``expires_in`` (seconds until the latest unused code expires, or
    None if no active code).
    """
    _validate(email, purpose)
    email = email.strip().lower()
    now = _now_utc()

    async with get_db() as db:
        async with db.execute(
            "SELECT created_at, expires_at FROM verification_codes "
            "WHERE identifier = ? AND purpose = ? AND used = 0 "
            "ORDER BY id DESC LIMIT 1",
            (email, purpose),
        ) as cur:
            row = await cur.fetchone()

    if row is None:
        return {"has_active_code": False, "cooldown_seconds_left": 0, "expires_in": None}

    try:
        created_at = _parse(row["created_at"])
        expires_at = _parse(row["expires_at"])
    except (ValueError, TypeError):
        return {"has_active_code": False, "cooldown_seconds_left": 0, "expires_in": None}

    expires_in = int((expires_at - now).total_seconds())
    has_active = expires_in > 0

    elapsed = (now - created_at).total_seconds()
    if 0 <= elapsed < RESEND_COOLDOWN_SECONDS:
        cooldown_left = int(RESEND_COOLDOWN_SECONDS - elapsed) or 1
    else:
        cooldown_left = 0

    return {
        "has_active_code": has_active,
        "cooldown_seconds_left": cooldown_left,
        "expires_in": expires_in if has_active else None,
    }
