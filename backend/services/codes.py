"""Activation code service.

Handles admin-side code creation (single reusable codes and one-time batches)
and user-side redemption. Membership day-grant is delegated to
``services.membership.grant_days`` via lazy import to avoid circular deps.

All code strings are normalized to upper-case on both write and read paths.
"""

from __future__ import annotations

import csv
import io
import logging
import secrets
from typing import Optional

import aiosqlite

from database import get_db

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_CODE_MIN_LEN = 3
_CODE_MAX_LEN = 64
_BATCH_MAX = 10000


def _normalize_code(code: str) -> str:
    if not isinstance(code, str):
        raise ValueError("激活码格式错误")
    return code.strip().upper()


def _row_to_code_dict(row: aiosqlite.Row) -> dict:
    # Tolerate pre-v8 rows where value_type / points columns may be missing.
    keys = row.keys() if hasattr(row, "keys") else []
    value_type = (row["value_type"] if "value_type" in keys else None) or "days"
    points = int(row["points"]) if "points" in keys and row["points"] is not None else 0
    return {
        "id": row["id"],
        "code": row["code"],
        "type": row["type"],
        "days": row["days"],
        "max_uses": row["max_uses"],
        "current_uses": row["current_uses"],
        "active": bool(row["active"]),
        "batch_id": row["batch_id"],
        "description": row["description"],
        "created_at": row["created_at"],
        "created_by": row["created_by"],
        "value_type": value_type,
        "points": points,
    }


# ---------------------------------------------------------------------------
# Redemption
# ---------------------------------------------------------------------------

async def redeem_code(user_id: int, code: str) -> dict:
    """Atomically redeem an activation code for ``user_id``.

    The redemption side (uses counter + redemption row) is committed first;
    granting the value (days or points) is delegated afterwards. If the grant
    call fails the redemption row stays in place and the caller sees the error.
    """
    normalized = _normalize_code(code)
    if not normalized:
        raise ValueError("请输入激活码")

    try:
        async with get_db() as db:
            async with db.execute(
                "SELECT * FROM activation_codes WHERE code = ?",
                (normalized,),
            ) as cur:
                row = await cur.fetchone()

            if row is None:
                raise ValueError("激活码不存在")
            if not row["active"]:
                raise ValueError("激活码已停用")
            if row["max_uses"] is not None and row["current_uses"] >= row["max_uses"]:
                raise ValueError("激活码已被全部使用")

            code_id = row["id"]
            days = int(row["days"] or 0)
            keys = row.keys() if hasattr(row, "keys") else []
            value_type = (row["value_type"] if "value_type" in keys else None) or "days"
            points = int(row["points"]) if "points" in keys and row["points"] is not None else 0

            # Already used by this user?
            async with db.execute(
                "SELECT 1 FROM code_redemptions WHERE code_id = ? AND user_id = ?",
                (code_id, user_id),
            ) as cur:
                if await cur.fetchone() is not None:
                    raise ValueError("您已使用过此激活码")

            # Atomic increment guarded by the same predicate as the lookup.
            cursor = await db.execute(
                """
                UPDATE activation_codes
                   SET current_uses = current_uses + 1
                 WHERE id = ?
                   AND active = 1
                   AND (max_uses IS NULL OR current_uses < max_uses)
                """,
                (code_id,),
            )
            if cursor.rowcount != 1:
                await db.rollback()
                raise ValueError("激活码已被全部使用")

            try:
                await db.execute(
                    "INSERT INTO code_redemptions (code_id, user_id) VALUES (?, ?)",
                    (code_id, user_id),
                )
            except aiosqlite.IntegrityError:
                # Concurrent redemption by the same user — undo the increment.
                await db.rollback()
                raise ValueError("您已使用过此激活码")

            await db.commit()
    except ValueError:
        raise
    except Exception as exc:
        logger.exception("redeem_code failed for user_id=%s code=%s", user_id, normalized)
        raise ValueError("激活码兑换失败，请稍后重试") from exc

    # Grant the value in a separate transaction.
    if value_type == "points":
        from services.points import grant_points  # lazy import
        try:
            new_balance = await grant_points(user_id, points, "redeem", ref_id=normalized)
        except Exception as exc:
            logger.exception(
                "grant_points failed AFTER successful code redemption: user_id=%s code=%s points=%s",
                user_id, normalized, points,
            )
            raise ValueError("积分发放失败，请联系管理员") from exc

        return {
            "success": True,
            "value_type": "points",
            "days_granted": 0,
            "days": 0,
            "points": points,
            "points_balance": new_balance,
            "new_member_until": None,
            "message": f"成功兑换 {points} 积分",
        }

    # Default: 'days' grant
    from services.membership import grant_days  # lazy to avoid circular import
    try:
        new_member_until = await grant_days(user_id, days, "code", normalized)
    except Exception as exc:
        logger.exception(
            "grant_days failed AFTER successful code redemption: user_id=%s code=%s days=%s",
            user_id, normalized, days,
        )
        raise ValueError("会员发放失败，请联系管理员") from exc

    return {
        "success": True,
        "value_type": "days",
        "days_granted": days,
        "days": days,
        "points": 0,
        "new_member_until": new_member_until,
        "message": f"成功兑换 {days} 天会员",
    }


async def peek_code(code: str) -> dict:
    """Read a code's metadata without consuming it. Returns ``valid`` + reason."""
    normalized = _normalize_code(code)
    if not normalized:
        return {
            "value_type": "days",
            "days": 0,
            "points": 0,
            "description": None,
            "valid": False,
            "reason": "请输入激活码",
        }

    async with get_db() as db:
        async with db.execute(
            "SELECT * FROM activation_codes WHERE code = ?",
            (normalized,),
        ) as cur:
            row = await cur.fetchone()

    if row is None:
        return {
            "value_type": "days",
            "days": 0,
            "points": 0,
            "description": None,
            "valid": False,
            "reason": "激活码不存在",
        }

    keys = row.keys() if hasattr(row, "keys") else []
    value_type = (row["value_type"] if "value_type" in keys else None) or "days"
    days = int(row["days"] or 0)
    points = int(row["points"]) if "points" in keys and row["points"] is not None else 0

    valid = True
    reason: Optional[str] = None
    if not row["active"]:
        valid = False
        reason = "激活码已停用"
    elif row["max_uses"] is not None and row["current_uses"] >= row["max_uses"]:
        valid = False
        reason = "激活码已被全部使用"

    return {
        "value_type": value_type,
        "days": days,
        "points": points,
        "description": row["description"],
        "valid": valid,
        "reason": reason,
    }


# ---------------------------------------------------------------------------
# Admin: create
# ---------------------------------------------------------------------------

def _validate_value_kind(value_type: str, days: int, points: int) -> None:
    if value_type == "days":
        if days < 1:
            raise ValueError("有效天数必须大于 0")
        if points != 0:
            raise ValueError("天数兑换码不应携带积分")
    elif value_type == "points":
        if points < 1:
            raise ValueError("积分必须大于 0")
        if days != 0:
            raise ValueError("积分兑换码不应携带天数")
    else:
        raise ValueError("value_type 只能为 'days' 或 'points'")


async def create_reusable_code(
    code: str,
    days: int,
    max_uses: Optional[int],
    description: Optional[str],
    created_by: str = "admin",
    value_type: str = "days",
    points: int = 0,
) -> int:
    """Insert a custom reusable code. Returns the new row id."""
    normalized = _normalize_code(code)
    if not (_CODE_MIN_LEN <= len(normalized) <= _CODE_MAX_LEN):
        raise ValueError(f"激活码长度需在 {_CODE_MIN_LEN}-{_CODE_MAX_LEN} 个字符之间")
    _validate_value_kind(value_type, days, points)
    if max_uses is not None and max_uses < 1:
        raise ValueError("使用次数上限必须大于 0")

    try:
        async with get_db() as db:
            cursor = await db.execute(
                """
                INSERT INTO activation_codes
                    (code, type, days, max_uses, current_uses, active,
                     description, created_by, value_type, points)
                VALUES (?, 'reusable', ?, ?, 0, 1, ?, ?, ?, ?)
                """,
                (normalized, days, max_uses, description, created_by, value_type, points),
            )
            await db.commit()
            return cursor.lastrowid
    except aiosqlite.IntegrityError as exc:
        raise ValueError("激活码已存在") from exc


async def create_batch(
    days: int,
    quantity: int,
    description: Optional[str],
    created_by: str = "admin",
    value_type: str = "days",
    points: int = 0,
) -> dict:
    """Generate ``quantity`` one-time codes in a single batch."""
    if not (1 <= quantity <= _BATCH_MAX):
        raise ValueError(f"数量必须在 1-{_BATCH_MAX} 之间")
    _validate_value_kind(value_type, days, points)

    from services.auth import generate_activation_code  # local import keeps deps tight

    batch_id = secrets.token_hex(6)
    generated: list[str] = []
    max_attempts_per_code = 5

    async with get_db() as db:
        try:
            for _ in range(quantity):
                inserted = False
                last_exc: Optional[Exception] = None
                for _attempt in range(max_attempts_per_code):
                    candidate = generate_activation_code(16)
                    try:
                        await db.execute(
                            """
                            INSERT INTO activation_codes
                                (code, type, days, max_uses, current_uses, active,
                                 batch_id, description, created_by, value_type, points)
                            VALUES (?, 'onetime', ?, 1, 0, 1, ?, ?, ?, ?, ?)
                            """,
                            (candidate, days, batch_id, description, created_by, value_type, points),
                        )
                        generated.append(candidate)
                        inserted = True
                        break
                    except aiosqlite.IntegrityError as exc:
                        last_exc = exc
                        continue
                if not inserted:
                    raise RuntimeError("生成激活码冲突，请重试") from last_exc
            await db.commit()
        except Exception:
            await db.rollback()
            raise

    return {"batch_id": batch_id, "codes": generated}


# ---------------------------------------------------------------------------
# Admin: list / update / export
# ---------------------------------------------------------------------------

async def list_codes(
    active_only: bool = False,
    batch_id: Optional[str] = None,
    limit: int = 200,
    offset: int = 0,
) -> list[dict]:
    """List codes for the admin panel (newest first)."""
    where: list[str] = []
    params: list = []
    if active_only:
        where.append("active = 1")
    if batch_id:
        where.append("batch_id = ?")
        params.append(batch_id)
    sql = "SELECT * FROM activation_codes"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend([max(1, min(limit, 1000)), max(0, offset)])

    async with get_db() as db:
        async with db.execute(sql, params) as cur:
            rows = await cur.fetchall()
    return [_row_to_code_dict(r) for r in rows]


async def update_code(
    code_id: int,
    active: Optional[bool] = None,
    max_uses: Optional[int] = None,
    description: Optional[str] = None,
) -> bool:
    """Patch a code. Only the supplied (non-None) fields are updated."""
    sets: list[str] = []
    params: list = []
    if active is not None:
        sets.append("active = ?")
        params.append(1 if active else 0)
    if max_uses is not None:
        if max_uses < 1:
            raise ValueError("使用次数上限必须大于 0")
        sets.append("max_uses = ?")
        params.append(max_uses)
    if description is not None:
        sets.append("description = ?")
        params.append(description)
    if not sets:
        return False

    params.append(code_id)
    async with get_db() as db:
        cursor = await db.execute(
            f"UPDATE activation_codes SET {', '.join(sets)} WHERE id = ?",
            params,
        )
        await db.commit()
        return cursor.rowcount == 1


async def delete_code(code_id: int) -> bool:
    """Delete an activation code and its redemption records."""
    async with get_db() as db:
        await db.execute("DELETE FROM code_redemptions WHERE code_id = ?", (code_id,))
        cursor = await db.execute("DELETE FROM activation_codes WHERE id = ?", (code_id,))
        await db.commit()
        return cursor.rowcount == 1


async def export_batch_csv(batch_id: str) -> str:
    """Return CSV content for the given batch."""
    async with get_db() as db:
        async with db.execute(
            """
            SELECT code, days, active, current_uses, max_uses, description, created_at
              FROM activation_codes
             WHERE batch_id = ?
             ORDER BY id ASC
            """,
            (batch_id,),
        ) as cur:
            rows = await cur.fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["code", "days", "active", "current_uses", "max_uses", "description", "created_at"]
    )
    for row in rows:
        writer.writerow(
            [
                row["code"],
                row["days"],
                int(bool(row["active"])),
                row["current_uses"],
                row["max_uses"] if row["max_uses"] is not None else "",
                row["description"] or "",
                row["created_at"],
            ]
        )
    return buf.getvalue()
