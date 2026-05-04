"""FastAPI dependency injectors for user / admin / member gates."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from database import get_db
from services.auth import decode_token

bearer_scheme = HTTPBearer(auto_error=False)

USER_FIELDS = (
    "id, username, email, phone, avatar, school, grade, learning_level, "
    "target_level, theme_preference, "
    "member_until, token_version, must_change_password, has_used_trial, "
    "has_easter_egg_used, lookup_count, generation_count, points, deleted_at, created_at"
)


def _parse_dt(value: Optional[object]) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def is_member_active(member_until: Optional[object]) -> bool:
    dt = _parse_dt(member_until)
    if dt is None:
        return False
    if dt.tzinfo is None:
        # Assume UTC for tz-naive timestamps stored by SQLite.
        dt = dt.replace(tzinfo=timezone.utc)
    return dt > datetime.now(timezone.utc)


async def _load_user(user_id: int) -> Optional[dict]:
    async with get_db() as db:
        async with db.execute(
            f"SELECT {USER_FIELDS} FROM users WHERE id = ?",
            (user_id,),
        ) as cursor:
            row = await cursor.fetchone()
    return dict(row) if row else None


USER_COOKIE_NAME = "user_token"


async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> dict:
    # Browser-native APIs (EventSource, <audio>, <img>) cannot attach a custom
    # Authorization header, so we accept either the bearer header (used by
    # axios) or the user_token cookie (set by login/register).
    token: Optional[str] = None
    if credentials and credentials.credentials:
        token = credentials.credentials
    if not token:
        token = request.cookies.get(USER_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    payload = decode_token(token, audience="user")
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录凭证无效")
    try:
        user_id = int(payload.get("sub", "0"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录凭证无效")
    if user_id <= 0:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录凭证无效")

    user = await _load_user(user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号不存在")
    if user.get("deleted_at"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号已注销")
    if user.get("token_version", 0) != payload.get("tv", 0):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录状态已失效，请重新登录")
    return user


async def get_optional_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Optional[dict]:
    has_header = bool(credentials and credentials.credentials)
    has_cookie = bool(request.cookies.get(USER_COOKIE_NAME))
    if not has_header and not has_cookie:
        return None
    try:
        return await get_current_user(request, credentials)
    except HTTPException:
        return None


async def require_member(user: dict = Depends(get_current_user)) -> dict:
    if not is_member_active(user.get("member_until")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="该功能仅会员可用",
        )
    return user


async def get_current_user_or_admin(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> dict:
    """Accept either a valid user token or a valid admin token."""
    # Try admin first (cookie or bearer).
    try:
        return await get_current_admin(request, credentials)
    except HTTPException:
        pass
    # Fall back to user (bearer header or user_token cookie).
    if (credentials and credentials.credentials) or request.cookies.get(USER_COOKIE_NAME):
        return await get_current_user(request, credentials)
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")


async def get_current_admin(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> dict:
    token = request.cookies.get("admin_token")
    if not token and credentials:
        token = credentials.credentials
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="管理员未登录")
    payload = decode_token(token, audience="admin")
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="管理员凭证无效")
    try:
        admin_id = int(payload.get("sub", "0"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="管理员凭证无效")

    async with get_db() as db:
        async with db.execute(
            "SELECT id, username, must_change_password, token_version, created_at "
            "FROM admin_users WHERE id = ?",
            (admin_id,),
        ) as cursor:
            row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="管理员不存在")
    admin = dict(row)
    if admin.get("token_version", 0) != payload.get("tv", 0):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="管理员登录已失效")
    return admin


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"
