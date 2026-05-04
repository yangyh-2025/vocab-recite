"""Authentication router — register / login / password / account-deletion flows.

All endpoints are mounted under ``/api/auth``. Captcha and email verification
codes are required as described in the spec.  Password hashing, JWT issuance,
and member-trial bookkeeping are delegated to ``services.*`` so this router
stays focused on HTTP shape and validation.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from database import get_db
from deps import (
    USER_COOKIE_NAME,
    USER_FIELDS,
    _load_user,
    get_client_ip,
    get_current_user,
    get_optional_user,
    is_member_active,
)
from models import (
    CaptchaResponse,
    ChangePasswordRequest,
    DeleteAccountRequest,
    LoginRequest,
    RecoverPasswordRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SendCodeRequest,
    TokenResponse,
    UserSelf,
)
from services import captcha_service, email_service, verification
from services import referral as referral_service
from services.auth import create_access_token, hash_password, verify_password
from services.membership import apply_easter_egg, get_membership_status
from services.validators import (
    is_email_domain_allowed,
    is_phone_prefix_allowed,
    normalize_phone,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])


# ---------------------------------------------------------------------------
# Login-failure tracking — captcha required after 3 failures within 10 minutes
# ---------------------------------------------------------------------------

_LOGIN_FAILURE_WINDOW_SECONDS = 10 * 60
_LOGIN_FAILURE_THRESHOLD = 3
_login_failures: dict[str, list[float]] = {}


def _prune_failures(identifier: str) -> list[float]:
    cutoff = time.time() - _LOGIN_FAILURE_WINDOW_SECONDS
    fails = [t for t in _login_failures.get(identifier, []) if t >= cutoff]
    if fails:
        _login_failures[identifier] = fails
    else:
        _login_failures.pop(identifier, None)
    return fails


def _record_login_failure(identifier: str) -> None:
    fails = _prune_failures(identifier)
    fails.append(time.time())
    _login_failures[identifier] = fails


def _clear_login_failures(identifier: str) -> None:
    _login_failures.pop(identifier, None)


def _login_requires_captcha(identifier: str) -> bool:
    return len(_prune_failures(identifier)) >= _LOGIN_FAILURE_THRESHOLD


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _user_to_self(row: dict) -> UserSelf:
    """Build the public ``UserSelf`` view from a ``users`` row dict."""
    status = await get_membership_status(int(row["id"]))
    return UserSelf(
        id=int(row["id"]),
        username=row["username"],
        email=row["email"],
        phone=row.get("phone"),
        avatar=row.get("avatar") or "🐱",
        school=row.get("school"),
        grade=row.get("grade"),
        learning_level=row.get("learning_level"),
        member_until=status["member_until"],
        is_member=bool(status["is_member"]),
        member_days_left=int(status["days_left"]),
        has_used_trial=bool(row.get("has_used_trial") or 0),
        has_easter_egg_used=bool(row.get("has_easter_egg_used") or 0),
        points=int(row.get("points") or 0),
        must_change_password=bool(row.get("must_change_password") or 0),
        created_at=row.get("created_at"),
    )


def _issue_token(row: dict) -> str:
    return create_access_token(
        subject=int(row["id"]),
        audience="user",
        token_version=int(row.get("token_version") or 0),
    )


# Cookie path mirrors the JWT lifetime (services.auth.ACCESS_TOKEN_EXPIRE_MINUTES,
# default 7 days). HttpOnly so JS can't read it; SameSite=Lax so EventSource and
# <audio>/<img> requests on the same origin still send it. The localStorage
# token continues to power axios calls — both transports stay in sync.
_USER_COOKIE_MAX_AGE = 60 * 60 * 24 * 7


def _set_user_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        key=USER_COOKIE_NAME,
        value=token,
        max_age=_USER_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )


def _clear_user_cookie(response: Response) -> None:
    response.delete_cookie(key=USER_COOKIE_NAME, path="/")


async def _verify_captcha_or_400(session_id: str, code: str, ip: Optional[str]) -> None:
    if not await captcha_service.is_captcha_enabled():
        return
    ok = await captcha_service.verify_captcha(session_id, code, ip)
    if not ok:
        raise HTTPException(status_code=400, detail="图形验证码错误或已过期")


# ---------------------------------------------------------------------------
# Captcha
# ---------------------------------------------------------------------------

@router.get("/captcha", response_model=CaptchaResponse)
async def get_captcha(request: Request) -> CaptchaResponse:
    ip = get_client_ip(request)
    try:
        result = await captcha_service.create_captcha(ip)
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    return CaptchaResponse(
        session_id=result["session_id"],
        image_base64=result.get("image_base64", ""),
    )


# ---------------------------------------------------------------------------
# Send verification code
# ---------------------------------------------------------------------------

@router.post("/send-code")
async def send_code(
    payload: SendCodeRequest,
    request: Request,
    current: Optional[dict] = Depends(get_optional_user),
):
    if payload.purpose not in verification.PURPOSES:
        raise HTTPException(status_code=400, detail="无效的验证用途")

    ip = get_client_ip(request)
    email = payload.email.strip().lower()

    await _verify_captcha_or_400(payload.captcha_session, payload.captcha_code, ip)

    # Whitelist enforcement: only block on register/rebind so existing accounts
    # whose email predates the policy can still reset / delete-account.
    if payload.purpose in ("register", "rebind") and not is_email_domain_allowed(email):
        raise HTTPException(status_code=400, detail="该邮箱后缀暂不支持，请使用主流邮箱（QQ/网易/Outlook 等）")

    # Per-purpose preconditions
    if payload.purpose == "register":
        async with get_db() as db:
            async with db.execute(
                "SELECT 1 FROM users WHERE deleted_at IS NULL AND LOWER(email) = ?",
                (email,),
            ) as cur:
                if await cur.fetchone():
                    raise HTTPException(status_code=400, detail="该邮箱已注册")

    elif payload.purpose == "reset":
        async with get_db() as db:
            async with db.execute(
                "SELECT 1 FROM users WHERE deleted_at IS NULL AND LOWER(email) = ?",
                (email,),
            ) as cur:
                if not await cur.fetchone():
                    raise HTTPException(status_code=400, detail="该邮箱未注册")

    elif payload.purpose == "delete_account":
        if not current:
            raise HTTPException(status_code=401, detail="未登录")
        if (current.get("email") or "").strip().lower() != email:
            raise HTTPException(status_code=400, detail="邮箱与当前账号不一致")

    elif payload.purpose == "rebind":
        if not current:
            raise HTTPException(status_code=401, detail="未登录")
        async with get_db() as db:
            async with db.execute(
                "SELECT id FROM users WHERE deleted_at IS NULL AND LOWER(email) = ?",
                (email,),
            ) as cur:
                row = await cur.fetchone()
                if row and int(row["id"]) != int(current["id"]):
                    raise HTTPException(status_code=400, detail="该邮箱已被其他账号绑定")

    elif payload.purpose == "change_password":
        if not current:
            raise HTTPException(status_code=401, detail="未登录")
        if (current.get("email") or "").strip().lower() != email:
            raise HTTPException(status_code=400, detail="邮箱与账号不匹配")

    # Pre-check rate limits before issuing the code so the user gets a clean
    # 429 with the Chinese reason rather than an opaque RuntimeError.
    ok, reason = await email_service.can_send_email(email, ip)
    if not ok:
        raise HTTPException(status_code=429, detail=reason)

    try:
        await verification.request_code(email, payload.purpose, ip)
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {"success": True}


# ---------------------------------------------------------------------------
# Register
# ---------------------------------------------------------------------------

@router.post("/register", response_model=TokenResponse)
async def register(payload: RegisterRequest, request: Request, response: Response) -> TokenResponse:
    ip = get_client_ip(request)
    email = payload.email.strip().lower()
    phone = normalize_phone(payload.phone)

    if not is_email_domain_allowed(email):
        raise HTTPException(status_code=400, detail="该邮箱后缀暂不支持，请使用主流邮箱（QQ/网易/Outlook 等）")
    if not phone or not is_phone_prefix_allowed(phone):
        raise HTTPException(status_code=400, detail="请输入正规的中国大陆三大运营商或广电手机号")

    await _verify_captcha_or_400(payload.captcha_session, payload.captcha_code, ip)

    if not await verification.verify_code(email, payload.code, "register"):
        raise HTTPException(status_code=400, detail="邮箱验证码错误或已过期")

    # Generate a temporary username if not provided.
    username = (payload.username or "").strip()
    if not username:
        suffix = secrets.token_hex(3).upper()
        username = f"用户_{suffix}"

    async with get_db() as db:
        # Ensure generated username is unique.
        for _attempt in range(5):
            async with db.execute(
                "SELECT 1 FROM users WHERE deleted_at IS NULL AND LOWER(username) = LOWER(?)",
                (username,),
            ) as cur:
                if not await cur.fetchone():
                    break
            suffix = secrets.token_hex(3).upper()
            username = f"用户_{suffix}"
        else:
            raise HTTPException(status_code=500, detail="无法生成唯一用户名，请重试")

        async with db.execute(
            "SELECT username, email, phone FROM users "
            "WHERE deleted_at IS NULL AND ("
            " LOWER(email) = LOWER(?) "
            " OR (phone IS NOT NULL AND phone = ?))",
            (email, phone),
        ) as cur:
            rows = await cur.fetchall()
            for row in rows:
                if (row["email"] or "").lower() == email:
                    raise HTTPException(status_code=400, detail="该邮箱已注册")
                if phone and row["phone"] == phone:
                    raise HTTPException(status_code=400, detail="该手机号已被绑定")

        cursor = await db.execute(
            """
            INSERT INTO users
                (username, email, phone, password_hash, avatar,
                 school, grade, learning_level)
            VALUES (?, ?, ?, ?, '🐱', ?, ?, ?)
            """,
            (
                username,
                email,
                phone,
                hash_password(payload.password),
                payload.school,
                payload.grade,
                payload.learning_level or "本科",
            ),
        )
        user_id = cursor.lastrowid
        await db.commit()

    # Membership bonuses are best-effort: failures must not block registration.
    if payload.school:
        try:
            await apply_easter_egg(user_id, payload.school)
        except Exception as exc:
            logger.warning("apply_easter_egg failed user=%s: %s", user_id, exc)

    # Invite-code path: grant 7 days of membership to both inviter and invitee.
    # No trial is granted here — the trial path was removed in favour of the
    # referral mechanic. Failures must not block registration.
    if payload.invite_code:
        try:
            await referral_service.apply_invite_code(
                user_id, payload.invite_code.strip().upper()
            )
        except ValueError as exc:
            logger.warning(
                "apply_invite_code failed user=%s code=%s: %s",
                user_id, payload.invite_code, exc,
            )
        except Exception as exc:
            logger.warning("apply_invite_code unexpected error user=%s: %s", user_id, exc)

    user_row = await _load_user(user_id)
    if not user_row:
        raise HTTPException(status_code=500, detail="账号创建失败")

    # Agent V3: kick off the cold-start daily learning pack so the new user
    # sees their first plan within ~1s. Best-effort — must not block signup.
    try:
        agent_jobs = getattr(request.app.state, "agent_jobs", None)
        if agent_jobs is not None:
            from datetime import date as _date
            try:
                from zoneinfo import ZoneInfo  # type: ignore
                _tz = ZoneInfo("Asia/Shanghai")
            except Exception:  # pragma: no cover
                from datetime import timedelta as _td, timezone as _tzmod
                _tz = _tzmod(_td(hours=8))
            from datetime import datetime as _dt
            today_iso = _dt.now(_tz).date().isoformat()
            await agent_jobs.enqueue(
                user_id=user_id,
                plan_date=today_iso,
                priority="instant",
                reason="signup",
            )
        else:
            logger.warning(
                "agent_jobs registry missing on signup; skipping cold-start enqueue user=%s",
                user_id,
            )
    except Exception as exc:
        logger.warning("agent cold-start enqueue failed user=%s: %s", user_id, exc)

    self_view = await _user_to_self(user_row)
    token = _issue_token(user_row)
    _set_user_cookie(response, request, token)
    logger.info("register success user=%s ip=%s", user_id, ip)
    return TokenResponse(access_token=token, user=self_view)


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, request: Request, response: Response) -> TokenResponse:
    ip = get_client_ip(request)
    identifier = payload.identifier.strip()
    if not identifier:
        raise HTTPException(status_code=400, detail="账号不能为空")

    failure_key = identifier.lower()

    if _login_requires_captcha(failure_key):
        if not payload.captcha_session or not payload.captcha_code:
            raise HTTPException(status_code=401, detail="请输入图形验证码")
        if not await captcha_service.verify_captcha(
            payload.captcha_session, payload.captcha_code, ip
        ):
            raise HTTPException(status_code=400, detail="图形验证码错误或已过期")
    elif payload.captcha_session and payload.captcha_code:
        # Caller volunteered a captcha — verify it but don't require it.
        if not await captcha_service.verify_captcha(
            payload.captcha_session, payload.captcha_code, ip
        ):
            raise HTTPException(status_code=400, detail="图形验证码错误或已过期")

    async with get_db() as db:
        async with db.execute(
            f"SELECT {USER_FIELDS}, password_hash FROM users "
            "WHERE deleted_at IS NULL AND ("
            " LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?) OR phone = ?)",
            (identifier, identifier, identifier),
        ) as cur:
            row = await cur.fetchone()

    if not row:
        _record_login_failure(failure_key)
        raise HTTPException(status_code=401, detail="账号或密码错误")

    user_dict = dict(row)
    if not verify_password(payload.password, user_dict.get("password_hash") or ""):
        _record_login_failure(failure_key)
        raise HTTPException(status_code=401, detail="账号或密码错误")

    _clear_login_failures(failure_key)
    user_dict.pop("password_hash", None)

    self_view = await _user_to_self(user_dict)
    token = _issue_token(user_dict)
    _set_user_cookie(response, request, token)
    logger.info("login success user=%s ip=%s", user_dict["id"], ip)
    return TokenResponse(access_token=token, user=self_view)


# ---------------------------------------------------------------------------
# Logout — bumps token_version so all outstanding JWTs are invalid
# ---------------------------------------------------------------------------

@router.post("/logout")
async def logout(response: Response, current: dict = Depends(get_current_user)):
    async with get_db() as db:
        await db.execute(
            "UPDATE users SET token_version = token_version + 1 WHERE id = ?",
            (current["id"],),
        )
        await db.commit()
    _clear_user_cookie(response)
    return {"success": True}


# ---------------------------------------------------------------------------
# Me
# ---------------------------------------------------------------------------

@router.get("/me", response_model=UserSelf)
async def me(current: dict = Depends(get_current_user)) -> UserSelf:
    return await _user_to_self(current)


# ---------------------------------------------------------------------------
# Change password (authenticated)
# ---------------------------------------------------------------------------

@router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    current: dict = Depends(get_current_user),
):
    ip = get_client_ip(request)
    await _verify_captcha_or_400(payload.captcha_session, payload.captcha_code, ip)

    email_lower = payload.email.strip().lower()
    if email_lower != (current.get("email") or "").strip().lower():
        raise HTTPException(status_code=400, detail="邮箱与账号不匹配")

    phone_input = (payload.phone or "").strip()
    phone_current = (current.get("phone") or "").strip()
    if phone_input != phone_current:
        raise HTTPException(status_code=400, detail="手机号与账号不匹配")

    if not await verification.verify_code(email_lower, payload.code, "change_password"):
        raise HTTPException(status_code=400, detail="验证码无效或已过期")

    async with get_db() as db:
        await db.execute(
            "UPDATE users SET password_hash = ?, "
            "token_version = COALESCE(token_version, 0) + 1, "
            "must_change_password = 0 "
            "WHERE id = ?",
            (hash_password(payload.new_password), current["id"]),
        )
        await db.commit()

    logger.info("change_password user=%s", current["id"])
    _clear_user_cookie(response)
    return {"success": True}


# ---------------------------------------------------------------------------
# Recover password (authenticated — uses 'reset' purpose code, no phone check)
# ---------------------------------------------------------------------------

@router.post("/recover-password")
async def recover_password(
    payload: RecoverPasswordRequest,
    request: Request,
    response: Response,
    current: dict = Depends(get_current_user),
):
    ip = get_client_ip(request)
    await _verify_captcha_or_400(payload.captcha_session, payload.captcha_code, ip)

    email_lower = payload.email.strip().lower()
    if email_lower != (current.get("email") or "").strip().lower():
        raise HTTPException(status_code=400, detail="邮箱与账号不匹配")

    phone_input = (payload.phone or "").strip()
    phone_current = (current.get("phone") or "").strip()
    if phone_input != phone_current:
        raise HTTPException(status_code=400, detail="手机号与账号不匹配")

    if not await verification.verify_code(email_lower, payload.code, "reset"):
        raise HTTPException(status_code=400, detail="验证码无效或已过期")

    async with get_db() as db:
        await db.execute(
            "UPDATE users SET password_hash = ?, "
            "token_version = COALESCE(token_version, 0) + 1, "
            "must_change_password = 0 "
            "WHERE id = ?",
            (hash_password(payload.new_password), current["id"]),
        )
        await db.commit()

    logger.info("recover_password user=%s", current["id"])
    _clear_user_cookie(response)
    return {"success": True}


# ---------------------------------------------------------------------------
# Reset password (forgot password — email + code)
# ---------------------------------------------------------------------------

@router.post("/reset-password")
async def reset_password(payload: ResetPasswordRequest):
    email = payload.email.strip().lower()
    if not await verification.verify_code(email, payload.code, "reset"):
        raise HTTPException(status_code=400, detail="邮箱验证码错误或已过期")

    async with get_db() as db:
        async with db.execute(
            "SELECT id FROM users WHERE deleted_at IS NULL AND LOWER(email) = ?",
            (email,),
        ) as cur:
            row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=400, detail="邮箱不存在")

        await db.execute(
            "UPDATE users SET password_hash = ?, "
            "token_version = token_version + 1, "
            "must_change_password = 0 "
            "WHERE id = ?",
            (hash_password(payload.new_password), row["id"]),
        )
        await db.commit()

    logger.info("reset_password user=%s", row["id"])
    return {"success": True}


# ---------------------------------------------------------------------------
# Delete account (soft delete, anonymise unique fields)
# ---------------------------------------------------------------------------

@router.post("/delete-account")
async def delete_account(
    payload: DeleteAccountRequest,
    response: Response,
    current: dict = Depends(get_current_user),
):
    user_id = int(current["id"])
    current_email = (current.get("email") or "").strip().lower()
    current_phone = (current.get("phone") or "") or ""

    if payload.email.strip().lower() != current_email:
        raise HTTPException(status_code=400, detail="邮箱不匹配")
    if (payload.phone or "").strip() != current_phone.strip():
        raise HTTPException(status_code=400, detail="手机号不匹配")

    if not await verification.verify_code(current_email, payload.code, "delete_account"):
        raise HTTPException(status_code=400, detail="邮箱验证码错误或已过期")

    suffix = hashlib.md5((current.get("username") or "").encode("utf-8")).hexdigest()[:8]
    new_username = f"deleted_{user_id}_{suffix}"
    new_email = f"deleted_{user_id}_{suffix}@deleted.local"

    from datetime import datetime, timezone

    deleted_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    async with get_db() as db:
        await db.execute(
            "UPDATE users SET deleted_at = ?, username = ?, email = ?, "
            "phone = NULL, token_version = token_version + 1 "
            "WHERE id = ?",
            (deleted_at, new_username, new_email, user_id),
        )
        await db.commit()

    logger.info("delete_account user=%s", user_id)
    _clear_user_cookie(response)
    return {"success": True}
