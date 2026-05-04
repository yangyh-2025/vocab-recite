"""Profile router — read/update endpoints for the logged-in user.

NOTE: ``/api/auth/me`` is implemented in routers/auth.py; this file intentionally
exposes a parallel ``/api/profile/me`` so the frontend can choose either path.
The two are functionally equivalent.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from database import get_db
from deps import _load_user, get_current_user, is_member_active
from models import ProfileUpdate, UserSelf
from services import tasks
from services.membership import apply_easter_egg, get_membership_status

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/profile", tags=["profile"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Allow alphanumerics, underscore, dash, dot, and CJK characters. No spaces.
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-一-鿿]{3,20}$")


def _user_to_self(row: dict, status: Optional[dict] = None) -> UserSelf:
    """Build a UserSelf payload from a users-table row + optional membership snapshot."""
    if status is not None:
        is_member = bool(status.get("is_member"))
        member_until = status.get("member_until")
        days_left = int(status.get("days_left") or 0)
    else:
        is_member = is_member_active(row.get("member_until"))
        member_until = row.get("member_until")
        days_left = 0

    return UserSelf(
        id=int(row["id"]),
        username=row["username"],
        email=row["email"],
        phone=row.get("phone"),
        avatar=row.get("avatar") or "🐱",
        school=row.get("school"),
        grade=row.get("grade"),
        learning_level=row.get("learning_level"),
        target_level=row.get("target_level"),
        theme_preference=row.get("theme_preference") or "system",
        member_until=member_until,
        is_member=is_member,
        member_days_left=days_left,
        has_used_trial=bool(row.get("has_used_trial") or 0),
        has_easter_egg_used=bool(row.get("has_easter_egg_used") or 0),
        points=int(row.get("points") or 0),
        must_change_password=bool(row.get("must_change_password") or 0),
        created_at=str(row.get("created_at")) if row.get("created_at") else None,
        agent_prefer_level=row.get("agent_prefer_level"),
        agent_topic_blacklist=row.get("agent_topic_blacklist"),
        agent_topic_whitelist=row.get("agent_topic_whitelist"),
        agent_topic_temp_blacklist=row.get("agent_topic_temp_blacklist"),
        agent_pause_until=row.get("agent_pause_until"),
    )


async def _build_self_response(user_id: int) -> UserSelf:
    user = await _load_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="账号不存在")
    try:
        status = await get_membership_status(user_id)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("get_membership_status failed for user=%s: %s", user_id, exc)
        status = None
    return _user_to_self(user, status)


def _validate_username(username: str) -> str:
    value = username.strip()
    if not value or any(ch.isspace() for ch in value):
        raise HTTPException(status_code=400, detail="用户名不能为空或包含空格")
    if not _USERNAME_RE.match(value):
        raise HTTPException(status_code=400, detail="用户名格式不合法（3-20位字母/数字/中文）")
    return value


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/me", response_model=UserSelf)
async def get_me(current: dict = Depends(get_current_user)) -> UserSelf:
    return await _build_self_response(int(current["id"]))


@router.put("/me", response_model=UserSelf)
async def update_me(
    body: ProfileUpdate,
    current: dict = Depends(get_current_user),
) -> UserSelf:
    user_id = int(current["id"])

    updates: list[tuple[str, object]] = []

    if body.username is not None:
        new_username = _validate_username(body.username)
        async with get_db() as db:
            async with db.execute(
                "SELECT id FROM users WHERE LOWER(username) = LOWER(?) "
                "AND id != ? AND deleted_at IS NULL",
                (new_username, user_id),
            ) as cur:
                clash = await cur.fetchone()
        if clash is not None:
            raise HTTPException(status_code=400, detail="用户名已被占用")
        updates.append(("username", new_username))

    if body.avatar is not None:
        avatar = body.avatar
        if len(avatar) > 8:
            raise HTTPException(status_code=400, detail="头像字符过长")
        updates.append(("avatar", avatar))

    if body.school is not None:
        school = body.school.strip()
        if len(school) > 64:
            raise HTTPException(status_code=400, detail="学校名称过长")
        updates.append(("school", school or None))

    if body.grade is not None:
        grade = body.grade.strip()
        if len(grade) > 32:
            raise HTTPException(status_code=400, detail="年级字段过长")
        updates.append(("grade", grade or None))

    if body.learning_level is not None:
        level = body.learning_level.strip()
        if len(level) > 32:
            raise HTTPException(status_code=400, detail="学习水平字段过长")
        updates.append(("learning_level", level or None))

    if body.target_level is not None:
        target = body.target_level.strip()
        if len(target) > 32:
            raise HTTPException(status_code=400, detail="学习目标字段过长")
        updates.append(("target_level", target or None))

    if body.theme_preference is not None:
        # Pydantic Literal already restricts to {'light','dark','system'}.
        updates.append(("theme_preference", body.theme_preference))

    if body.agent_prefer_level is not None:
        level = body.agent_prefer_level.strip()
        if level and level not in {"A1", "A2", "B1", "B2", "C1", "C2"}:
            raise HTTPException(status_code=400, detail="学习水平偏好不合法")
        updates.append(("agent_prefer_level", level or None))

    if body.agent_topic_blacklist is not None:
        raw = body.agent_topic_blacklist.strip()
        if raw:
            try:
                parsed = json.loads(raw)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="话题黑名单需为 JSON 数组")
            if not isinstance(parsed, list) or not all(isinstance(x, str) for x in parsed):
                raise HTTPException(status_code=400, detail="话题黑名单需为字符串数组")
            cleaned = [x.strip() for x in parsed if x and x.strip()][:20]
            updates.append(("agent_topic_blacklist", json.dumps(cleaned, ensure_ascii=False)))
        else:
            updates.append(("agent_topic_blacklist", None))

    if body.agent_topic_whitelist is not None:
        raw = body.agent_topic_whitelist.strip()
        if raw:
            try:
                parsed = json.loads(raw)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="话题白名单需为 JSON 数组")
            if not isinstance(parsed, list) or not all(isinstance(x, str) for x in parsed):
                raise HTTPException(status_code=400, detail="话题白名单需为字符串数组")
            cleaned = [x.strip() for x in parsed if x and x.strip()][:20]
            updates.append(("agent_topic_whitelist", json.dumps(cleaned, ensure_ascii=False)))
        else:
            updates.append(("agent_topic_whitelist", None))

    if body.agent_pause_until is not None:
        raw = body.agent_pause_until.strip()
        if not raw:
            updates.append(("agent_pause_until", None))
        else:
            try:
                ts = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="暂停时间格式不合法 (需 ISO 8601)")
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            now_utc = datetime.now(timezone.utc)
            cap = now_utc + timedelta(days=30)
            if ts > cap:
                ts = cap
            updates.append(("agent_pause_until", ts.isoformat()))

    if updates:
        set_clause = ", ".join(f"{col} = ?" for col, _ in updates)
        params = [val for _, val in updates] + [user_id]
        async with get_db() as db:
            await db.execute(
                f"UPDATE users SET {set_clause} WHERE id = ?",
                tuple(params),
            )
            await db.commit()
        logger.info("profile updated user=%s fields=%s", user_id, [c for c, _ in updates])

    # Opportunistically grant complete_profile / bind_phone task rewards.
    try:
        await tasks.auto_check_and_claim(user_id)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("auto_check_and_claim failed for user=%s: %s", user_id, exc)

    return await _build_self_response(user_id)


@router.post("/me/easter-egg")
async def trigger_easter_egg(current: dict = Depends(get_current_user)) -> dict:
    user_id = int(current["id"])

    user = await _load_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="账号不存在")

    school = (user.get("school") or "").strip()
    if not school:
        return {
            "success": False,
            "message": "请先填写学校信息",
            "new_member_until": None,
        }

    try:
        new_until = await apply_easter_egg(user_id, school)
    except Exception as exc:
        logger.error("apply_easter_egg failed for user=%s: %s", user_id, exc)
        raise HTTPException(status_code=500, detail="彩蛋发放失败")

    if new_until:
        return {
            "success": True,
            "message": "🎉 校友福利！获得 7 天会员奖励",
            "new_member_until": new_until,
        }
    return {
        "success": False,
        "message": "未触发彩蛋（可能已使用过）",
        "new_member_until": None,
    }
