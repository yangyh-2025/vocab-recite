"""Admin backend router.

Endpoints under ``/api/admin``: admin auth (cookie-based), dashboard metrics,
LLM/TTS/SMTP/captcha config, activation code management, and user management.

All endpoints require ``Depends(get_current_admin)`` except ``/login`` and
``/logout``. SMTP password is Fernet-encrypted at rest via ``encrypt_str``.
"""

from __future__ import annotations

import asyncio
import io
import logging
import time
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse

from database import get_db
from deps import get_client_ip, get_current_admin
from models import (
    ActivationCodeBatchCreate,
    ActivationCodeBatchOut,
    ActivationCodeCreate,
    ActivationCodeOut,
    ActivationCodeUpdate,
    AdminBanRequest,
    AdminCaptchaSettings,
    AdminChangePasswordRequest,
    AdminEmailSettings,
    AdminEmailSettingsView,
    AdminEmailTest,
    AdminLLMSettings,
    AdminLoginRequest,
    AdminLoginResponse,
    AdminMarketingEmailRequest,
    AdminMarketingEmailResponse,
    AdminMarketingPreviewResponse,
    AdminProfile,
    AdminResetUserPasswordRequest,
    AdminUserOut,
    DashboardMetrics,
    GrantDaysRequest,
)
from services import codes as codes_service
from services import membership as membership_service
from services.auth import (
    create_access_token,
    decrypt_str,
    encrypt_str,
    hash_password,
    verify_password,
)
from services.email_service import send_email

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["admin"])

ADMIN_TOKEN_COOKIE = "admin_token"
ADMIN_TOKEN_MAX_AGE = 7 * 24 * 60 * 60  # 7 days
ADMIN_LLM_KEYS = (
    "llm_api_key",
    "llm_base_url",
    "llm_model",
    "tts_api_key",
    "tts_base_url",
    "tts_model",
    "tts_voice",
)
ADMIN_EMAIL_KEYS = (
    "smtp_host",
    "smtp_port",
    "smtp_user",
    "smtp_from",
    "smtp_from_name",
    "smtp_use_tls",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _read_admin_settings(prefix_keys: tuple[str, ...]) -> dict[str, str]:
    """Read ``admin.<key>`` rows from the settings table for the given keys."""
    if not prefix_keys:
        return {}
    placeholders = ",".join(["?"] * len(prefix_keys))
    full_keys = tuple(f"admin.{k}" for k in prefix_keys)
    async with get_db() as db:
        async with db.execute(
            f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
            full_keys,
        ) as cursor:
            rows = await cursor.fetchall()
    return {row["key"][len("admin."):]: row["value"] for row in rows}


async def _write_admin_setting(db, key: str, value: str) -> None:
    await db.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        (f"admin.{key}", value),
    )


def _is_https(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    forwarded_proto = request.headers.get("X-Forwarded-Proto", "").lower()
    return forwarded_proto == "https"


def _set_admin_cookie(response: Response, token: str, secure: bool) -> None:
    response.set_cookie(
        key=ADMIN_TOKEN_COOKIE,
        value=token,
        max_age=ADMIN_TOKEN_MAX_AGE,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )


def _user_membership_view(member_until: Optional[str]) -> tuple[bool, int]:
    """Compute (is_member, days_left) from a stored member_until string."""
    if not member_until:
        return False, 0
    try:
        from datetime import datetime
        import math

        try:
            dt = datetime.strptime(member_until, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            dt = datetime.fromisoformat(member_until.replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.replace(tzinfo=None)
        now = datetime.utcnow()
        if dt <= now:
            return False, 0
        seconds = (dt - now).total_seconds()
        days_left = max(1, math.ceil(seconds / 86400))
        return True, days_left
    except Exception:
        return False, 0


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

@router.post("/login", response_model=AdminLoginResponse)
async def admin_login(payload: AdminLoginRequest, request: Request, response: Response):
    username = (payload.username or "").strip()
    if not username or not payload.password:
        raise HTTPException(status_code=400, detail="用户名和密码不能为空")

    async with get_db() as db:
        async with db.execute(
            "SELECT id, username, password_hash, must_change_password, token_version "
            "FROM admin_users WHERE LOWER(username) = LOWER(?)",
            (username,),
        ) as cursor:
            row = await cursor.fetchone()

    if not row or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
        )

    admin = dict(row)
    token = create_access_token(
        subject=admin["id"],
        audience="admin",
        token_version=int(admin.get("token_version") or 0),
    )
    _set_admin_cookie(response, token, secure=_is_https(request))
    logger.info("admin login ok: id=%s username=%s ip=%s",
                admin["id"], admin["username"], get_client_ip(request))
    return AdminLoginResponse(
        success=True,
        must_change_password=bool(admin.get("must_change_password")),
    )


@router.post("/logout")
async def admin_logout(response: Response, admin: dict = Depends(get_current_admin)):
    """Bump token_version to invalidate any outstanding tokens, clear cookie."""
    async with get_db() as db:
        await db.execute(
            "UPDATE admin_users SET token_version = token_version + 1 WHERE id = ?",
            (admin["id"],),
        )
        await db.commit()
    response.delete_cookie(ADMIN_TOKEN_COOKIE, path="/")
    return {"success": True}


@router.get("/me", response_model=AdminProfile)
async def admin_me(admin: dict = Depends(get_current_admin)):
    return AdminProfile(
        id=admin["id"],
        username=admin["username"],
        must_change_password=bool(admin.get("must_change_password")),
    )


@router.post("/change-password", response_model=AdminLoginResponse)
async def admin_change_password(
    payload: AdminChangePasswordRequest,
    request: Request,
    response: Response,
    admin: dict = Depends(get_current_admin),
):
    async with get_db() as db:
        async with db.execute(
            "SELECT password_hash FROM admin_users WHERE id = ?",
            (admin["id"],),
        ) as cursor:
            row = await cursor.fetchone()
    if not row or not verify_password(payload.old_password, row["password_hash"]):
        raise HTTPException(status_code=400, detail="原密码不正确")

    new_hash = hash_password(payload.new_password)
    async with get_db() as db:
        await db.execute(
            """
            UPDATE admin_users
               SET password_hash = ?,
                   token_version = token_version + 1,
                   must_change_password = 0
             WHERE id = ?
            """,
            (new_hash, admin["id"]),
        )
        await db.commit()

    # Re-issue cookie with the bumped token_version so the active session keeps working.
    new_tv = int(admin.get("token_version") or 0) + 1
    token = create_access_token(
        subject=admin["id"], audience="admin", token_version=new_tv
    )
    _set_admin_cookie(response, token, secure=_is_https(request))
    return AdminLoginResponse(success=True, must_change_password=False)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@router.get("/dashboard/metrics", response_model=DashboardMetrics)
async def dashboard_metrics(_admin: dict = Depends(get_current_admin)):
    async def _scalar(db, sql: str, params: tuple = ()) -> int:
        async with db.execute(sql, params) as cur:
            row = await cur.fetchone()
        if not row:
            return 0
        # Row may come from SELECT col -> use index 0.
        try:
            value = row[0]
        except Exception:
            value = list(row)[0]
        return int(value or 0)

    async with get_db() as db:
        users_total = await _scalar(
            db, "SELECT COUNT(*) FROM users WHERE deleted_at IS NULL"
        )
        users_today = await _scalar(
            db,
            "SELECT COUNT(*) FROM users "
            "WHERE deleted_at IS NULL AND date(created_at) = date('now')",
        )
        members_active = await _scalar(
            db,
            "SELECT COUNT(*) FROM users "
            "WHERE deleted_at IS NULL AND member_until > datetime('now')",
        )
        members_today = await _scalar(
            db,
            "SELECT COUNT(*) FROM users "
            "WHERE deleted_at IS NULL "
            "  AND member_until > datetime('now') "
            "  AND date(created_at) = date('now')",
        )
        dau = await _scalar(
            db,
            "SELECT COUNT(DISTINCT user_id) FROM user_actions "
            "WHERE date(created_at) = date('now')",
        )
        wau = await _scalar(
            db,
            "SELECT COUNT(DISTINCT user_id) FROM user_actions "
            "WHERE created_at >= datetime('now', '-7 days')",
        )
        mau = await _scalar(
            db,
            "SELECT COUNT(DISTINCT user_id) FROM user_actions "
            "WHERE created_at >= datetime('now', '-30 days')",
        )
        guest_lookups_today = await _scalar(
            db,
            "SELECT COALESCE(SUM(count), 0) FROM guest_lookup_log "
            "WHERE lookup_date = date('now')",
        )
        user_lookups_today = await _scalar(
            db,
            "SELECT COUNT(*) FROM user_actions "
            "WHERE action = 'lookup' AND date(created_at) = date('now')",
        )
        articles_today = await _scalar(
            db,
            "SELECT COUNT(*) FROM user_articles "
            "WHERE date(created_at) = date('now')",
        )
        redemptions_today = await _scalar(
            db,
            "SELECT COUNT(*) FROM code_redemptions "
            "WHERE date(redeemed_at) = date('now')",
        )
        redemptions_total = await _scalar(
            db, "SELECT COUNT(*) FROM code_redemptions"
        )
        code_active_total = await _scalar(
            db, "SELECT COUNT(*) FROM activation_codes WHERE active = 1"
        )

    return DashboardMetrics(
        users_total=users_total,
        users_today=users_today,
        members_active=members_active,
        members_today=members_today,
        dau=dau,
        wau=wau,
        mau=mau,
        lookups_today=guest_lookups_today + user_lookups_today,
        articles_today=articles_today,
        redemptions_today=redemptions_today,
        redemptions_total=redemptions_total,
        code_active_total=code_active_total,
    )


# ---------------------------------------------------------------------------
# Settings: LLM / TTS
# ---------------------------------------------------------------------------

@router.get("/settings/llm", response_model=AdminLLMSettings)
async def get_llm_settings(_admin: dict = Depends(get_current_admin)):
    raw = await _read_admin_settings(ADMIN_LLM_KEYS)
    return AdminLLMSettings(
        llm_api_key=raw.get("llm_api_key", ""),
        llm_base_url=raw.get("llm_base_url", ""),
        llm_model=raw.get("llm_model", ""),
        tts_api_key=raw.get("tts_api_key", ""),
        tts_base_url=raw.get("tts_base_url", ""),
        tts_model=raw.get("tts_model", ""),
        tts_voice=raw.get("tts_voice") or "Chloe",
    )


@router.put("/settings/llm")
async def update_llm_settings(
    payload: AdminLLMSettings,
    _admin: dict = Depends(get_current_admin),
):
    data = payload.model_dump(exclude_unset=True)
    async with get_db() as db:
        for key in ADMIN_LLM_KEYS:
            if key in data and data[key] is not None:
                await _write_admin_setting(db, key, str(data[key]))
        await db.commit()
    return {"success": True}


# ---------------------------------------------------------------------------
# Settings: SMTP / Email
# ---------------------------------------------------------------------------

@router.get("/settings/email", response_model=AdminEmailSettingsView)
async def get_email_settings(_admin: dict = Depends(get_current_admin)):
    keys = ADMIN_EMAIL_KEYS + ("smtp_password_enc",)
    raw = await _read_admin_settings(keys)

    try:
        port = int(raw.get("smtp_port", "465") or "465")
    except (ValueError, TypeError):
        port = 465

    use_tls_raw = raw.get("smtp_use_tls", "1")
    use_tls = (use_tls_raw or "1") not in ("0", "false", "False", "")

    return AdminEmailSettingsView(
        smtp_host=raw.get("smtp_host", "") or "",
        smtp_port=port,
        smtp_user=raw.get("smtp_user", "") or "",
        smtp_password_set=bool(raw.get("smtp_password_enc")),
        smtp_from=raw.get("smtp_from", "") or "",
        smtp_from_name=(raw.get("smtp_from_name") or "文中背单词"),
        smtp_use_tls=use_tls,
    )


@router.put("/settings/email")
async def update_email_settings(
    payload: AdminEmailSettings,
    _admin: dict = Depends(get_current_admin),
):
    data = payload.model_dump(exclude_unset=True)
    async with get_db() as db:
        if data.get("smtp_host") is not None:
            await _write_admin_setting(db, "smtp_host", str(data["smtp_host"]))
        if data.get("smtp_port") is not None:
            await _write_admin_setting(db, "smtp_port", str(int(data["smtp_port"])))
        if data.get("smtp_user") is not None:
            await _write_admin_setting(db, "smtp_user", str(data["smtp_user"]))
        if data.get("smtp_from") is not None:
            await _write_admin_setting(db, "smtp_from", str(data["smtp_from"]))
        if data.get("smtp_from_name") is not None:
            await _write_admin_setting(db, "smtp_from_name", str(data["smtp_from_name"]))
        if data.get("smtp_use_tls") is not None:
            await _write_admin_setting(
                db, "smtp_use_tls", "1" if data["smtp_use_tls"] else "0"
            )
        smtp_password = data.get("smtp_password")
        if smtp_password is not None and smtp_password != "":
            encrypted = encrypt_str(smtp_password)
            await _write_admin_setting(db, "smtp_password_enc", encrypted)
        await db.commit()
    return {"success": True}


@router.post("/settings/email/test")
async def test_email_settings(
    payload: AdminEmailTest,
    _admin: dict = Depends(get_current_admin),
):
    subject = "【文中背单词】SMTP 测试"
    html = (
        "<!doctype html><html><body style=\"font-family:-apple-system,BlinkMacSystemFont,"
        "'Segoe UI',sans-serif;padding:24px;color:#1f2937;\">"
        "<h2 style=\"color:#5b8def;margin:0 0 16px;\">文中背单词 SMTP 测试</h2>"
        "<p>这是一封来自管理后台的测试邮件，收到即表示 SMTP 配置成功。</p>"
        "<p style=\"color:#94a3b8;font-size:12px;\">此邮件由系统自动发送，请勿直接回复。</p>"
        "</body></html>"
    )
    text = "文中背单词 SMTP 测试\n\n这是一封来自管理后台的测试邮件，收到即表示 SMTP 配置成功。"
    try:
        await send_email(payload.to, subject, html, text)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.exception("admin email test failed")
        raise HTTPException(status_code=500, detail=f"邮件发送失败: {exc}")
    return {"success": True, "message": "测试邮件已发送"}


# ---------------------------------------------------------------------------
# Marketing email — privacy: each recipient is sent INDIVIDUALLY (no BCC).
# ---------------------------------------------------------------------------

def _marketing_recipient_query(target: str) -> tuple[str, tuple]:
    """Return (sql, params) selecting users.email for the given target filter."""
    base = (
        "SELECT email FROM users "
        "WHERE deleted_at IS NULL AND email IS NOT NULL AND email != ''"
    )
    if target == "members":
        return base + " AND member_until > datetime('now')", ()
    if target == "non_members":
        return base + " AND (member_until IS NULL OR member_until <= datetime('now'))", ()
    return base, ()


@router.get("/marketing/preview", response_model=AdminMarketingPreviewResponse)
async def preview_marketing_targets(
    target: Literal["all", "members", "non_members"] = "all",
    _admin: dict = Depends(get_current_admin),
):
    sql, params = _marketing_recipient_query(target)
    count_sql = f"SELECT COUNT(*) AS c FROM ({sql})"
    async with get_db() as db:
        async with db.execute(count_sql, params) as cur:
            row = await cur.fetchone()
    total = int(row["c"]) if row else 0
    return AdminMarketingPreviewResponse(total_recipients=total, target=target)


@router.post("/marketing/send", response_model=AdminMarketingEmailResponse)
async def send_marketing_email(
    req: AdminMarketingEmailRequest,
    _admin: dict = Depends(get_current_admin),
):
    sql, params = _marketing_recipient_query(req.target)
    async with get_db() as db:
        async with db.execute(sql, params) as cur:
            rows = await cur.fetchall()

    emails = [row["email"] for row in rows]
    total = len(emails)
    sent = 0
    failed = 0
    skipped = 0
    failed_emails: list[str] = []
    throttle_seconds = req.throttle_ms / 1000.0
    started = time.monotonic()

    for email in emails:
        addr = (email or "").strip()
        if not addr or "@" not in addr:
            skipped += 1
            continue
        try:
            # Each user receives an individual send — no BCC, no batching.
            await send_email(addr, req.subject, req.html_body, req.text_body)
            sent += 1
        except Exception as exc:
            failed += 1
            failed_emails.append(addr)
            logger.warning("Marketing send failed to %s: %s", addr, exc)
        if throttle_seconds > 0:
            await asyncio.sleep(throttle_seconds)

    duration = time.monotonic() - started
    return AdminMarketingEmailResponse(
        total_recipients=total,
        sent=sent,
        failed=failed,
        skipped=skipped,
        failed_emails=failed_emails,
        duration_seconds=round(duration, 3),
    )


# ---------------------------------------------------------------------------
# Settings: Captcha
# ---------------------------------------------------------------------------

@router.get("/settings/captcha", response_model=AdminCaptchaSettings)
async def get_captcha_settings(_admin: dict = Depends(get_current_admin)):
    raw = await _read_admin_settings(("captcha_enabled",))
    enabled_raw = raw.get("captcha_enabled", "1")
    enabled = (enabled_raw or "1") not in ("0", "false", "False", "")
    return AdminCaptchaSettings(enabled=enabled)


@router.put("/settings/captcha")
async def update_captcha_settings(
    payload: AdminCaptchaSettings,
    _admin: dict = Depends(get_current_admin),
):
    async with get_db() as db:
        await _write_admin_setting(
            db, "captcha_enabled", "1" if payload.enabled else "0"
        )
        await db.commit()
    return {"success": True}


# ---------------------------------------------------------------------------
# Activation codes
# ---------------------------------------------------------------------------

@router.get("/codes", response_model=list[ActivationCodeOut])
async def list_activation_codes(
    active_only: bool = False,
    batch_id: Optional[str] = None,
    limit: int = 200,
    offset: int = 0,
    _admin: dict = Depends(get_current_admin),
):
    rows = await codes_service.list_codes(
        active_only=active_only,
        batch_id=batch_id,
        limit=limit,
        offset=offset,
    )
    return [ActivationCodeOut(**row) for row in rows]


@router.post("/codes/reusable", response_model=ActivationCodeOut)
async def create_reusable_activation_code(
    payload: ActivationCodeCreate,
    admin: dict = Depends(get_current_admin),
):
    try:
        new_id = await codes_service.create_reusable_code(
            code=payload.code,
            days=payload.days,
            max_uses=payload.max_uses,
            description=payload.description,
            created_by=admin["username"],
            value_type=payload.value_type,
            points=payload.points,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    async with get_db() as db:
        async with db.execute(
            "SELECT * FROM activation_codes WHERE id = ?", (new_id,)
        ) as cursor:
            row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=500, detail="创建后未能读取激活码")

    keys = row.keys() if hasattr(row, "keys") else []
    return ActivationCodeOut(
        id=row["id"],
        code=row["code"],
        type=row["type"],
        days=row["days"],
        max_uses=row["max_uses"],
        current_uses=row["current_uses"],
        active=bool(row["active"]),
        batch_id=row["batch_id"],
        description=row["description"],
        created_at=row["created_at"],
        created_by=row["created_by"],
        value_type=(row["value_type"] if "value_type" in keys else None) or "days",
        points=int(row["points"]) if "points" in keys and row["points"] is not None else 0,
    )


@router.post("/codes/batch", response_model=ActivationCodeBatchOut)
async def create_activation_code_batch(
    payload: ActivationCodeBatchCreate,
    admin: dict = Depends(get_current_admin),
):
    try:
        result = await codes_service.create_batch(
            days=payload.days,
            quantity=payload.quantity,
            description=payload.description,
            created_by=admin["username"],
            value_type=payload.value_type,
            points=payload.points,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return ActivationCodeBatchOut(
        batch_id=result["batch_id"],
        codes=result["codes"],
    )


@router.patch("/codes/{code_id}")
async def update_activation_code(
    code_id: int,
    payload: ActivationCodeUpdate,
    _admin: dict = Depends(get_current_admin),
):
    try:
        ok = await codes_service.update_code(
            code_id=code_id,
            active=payload.active,
            max_uses=payload.max_uses,
            description=payload.description,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=404, detail="激活码不存在或无字段需要更新")
    return {"success": True}


@router.get("/codes/batch/{batch_id}/export")
async def export_activation_code_batch(
    batch_id: str,
    _admin: dict = Depends(get_current_admin),
):
    csv_text = await codes_service.export_batch_csv(batch_id)
    if not csv_text:
        raise HTTPException(status_code=404, detail="批次不存在或无激活码")
    # utf-8-sig adds a BOM so Excel opens Chinese descriptions correctly.
    body = csv_text.encode("utf-8-sig")
    filename = f"codes_{batch_id}.csv"
    return StreamingResponse(
        io.BytesIO(body),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(body)),
        },
    )


@router.delete("/codes/{code_id}")
async def delete_activation_code(
    code_id: int,
    _admin: dict = Depends(get_current_admin),
):
    ok = await codes_service.delete_code(code_id)
    if not ok:
        raise HTTPException(status_code=404, detail="激活码不存在")
    return {"success": True}


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

@router.get("/users", response_model=list[AdminUserOut])
async def list_admin_users(
    q: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    _admin: dict = Depends(get_current_admin),
):
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))

    sql = (
        "SELECT id, username, email, phone, member_until, deleted_at, created_at "
        "FROM users"
    )
    params: list = []
    if q:
        sql += " WHERE username LIKE ? OR email LIKE ? OR phone LIKE ?"
        like = f"%{q.strip()}%"
        params.extend([like, like, like])
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    async with get_db() as db:
        async with db.execute(sql, params) as cursor:
            rows = await cursor.fetchall()

    out: list[AdminUserOut] = []
    for row in rows:
        is_member, days_left = _user_membership_view(row["member_until"])
        out.append(
            AdminUserOut(
                id=row["id"],
                username=row["username"],
                email=row["email"],
                phone=row["phone"],
                member_until=row["member_until"],
                is_member=is_member,
                member_days_left=days_left,
                deleted_at=row["deleted_at"],
                created_at=row["created_at"],
            )
        )
    return out


@router.post("/users/grant")
async def admin_grant_days(
    payload: GrantDaysRequest,
    admin: dict = Depends(get_current_admin),
):
    async with get_db() as db:
        async with db.execute(
            "SELECT id, deleted_at FROM users WHERE id = ?", (payload.user_id,)
        ) as cursor:
            row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="用户不存在")

    note = (payload.note or "").strip()
    ref = f"admin:{admin['username']}:{note}"
    try:
        new_member_until = await membership_service.grant_days(
            payload.user_id, payload.days, "admin", ref
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"success": True, "new_member_until": new_member_until}


@router.post("/users/reset-password")
async def admin_reset_user_password(
    payload: AdminResetUserPasswordRequest,
    _admin: dict = Depends(get_current_admin),
):
    async with get_db() as db:
        async with db.execute(
            "SELECT id, deleted_at FROM users WHERE id = ?",
            (payload.user_id,),
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="用户不存在")
        if row["deleted_at"]:
            raise HTTPException(status_code=400, detail="该账号已注销/封禁，无法重置密码")

        new_hash = hash_password(payload.new_password)
        await db.execute(
            """
            UPDATE users
               SET password_hash = ?,
                   token_version = token_version + 1,
                   must_change_password = 1
             WHERE id = ?
            """,
            (new_hash, payload.user_id),
        )
        await db.commit()
    return {"success": True}


@router.post("/users/ban")
async def admin_ban_user(
    payload: AdminBanRequest,
    _admin: dict = Depends(get_current_admin),
):
    """Soft-ban via reusing ``deleted_at`` (no separate banned column).

    We bump ``token_version`` so any active session is invalidated.
    """
    async with get_db() as db:
        async with db.execute(
            "SELECT id, deleted_at FROM users WHERE id = ?", (payload.user_id,)
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="用户不存在")
        if row["deleted_at"]:
            return {"success": True}
        await db.execute(
            """
            UPDATE users
               SET deleted_at = datetime('now'),
                   token_version = token_version + 1
             WHERE id = ?
            """,
            (payload.user_id,),
        )
        await db.commit()
    return {"success": True}


@router.post("/users/unban")
async def admin_unban_user(
    payload: AdminBanRequest,
    _admin: dict = Depends(get_current_admin),
):
    async with get_db() as db:
        async with db.execute(
            "SELECT id, deleted_at FROM users WHERE id = ?", (payload.user_id,)
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="用户不存在")
        await db.execute(
            "UPDATE users SET deleted_at = NULL WHERE id = ?",
            (payload.user_id,),
        )
        await db.commit()
    return {"success": True}
