"""SMTP email delivery + verification-code templates + rate limiting.

Reads SMTP config from the ``admin.smtp_*`` settings namespace (the password
is Fernet-encrypted at rest). Rate-limit state lives in the
``email_send_log`` table seeded by ``database.init_db``.
"""

from __future__ import annotations

import logging
from email.message import EmailMessage

import aiosmtplib

from database import get_db
from services.auth import decrypt_str

logger = logging.getLogger(__name__)

BRAND_COLOR = "#5b8def"
SITE_NAME = "文中背单词"
CODE_TTL_MINUTES = 5

_PURPOSE_META = {
    "register": ("【文中背单词】请验证您的邮箱", "邮箱注册验证"),
    "reset": ("【文中背单词】重置密码验证码", "重置登录密码"),
    "delete_account": ("【文中背单词】注销账户验证码", "注销当前账户"),
    "rebind": ("【文中背单词】更换绑定邮箱验证码", "更换绑定邮箱"),
}


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

async def get_email_config() -> dict:
    """Return decrypted SMTP config from the admin.smtp_* settings."""
    async with get_db() as db:
        async with db.execute(
            "SELECT key, value FROM settings WHERE key LIKE 'admin.smtp_%'"
        ) as cursor:
            rows = await cursor.fetchall()
            raw = {row["key"][len("admin."):]: row["value"] for row in rows}

    try:
        port = int(raw.get("smtp_port", "465") or "465")
    except ValueError:
        port = 465

    user = raw.get("smtp_user", "").strip()
    from_addr = raw.get("smtp_from", "").strip() or user

    return {
        "host": raw.get("smtp_host", "").strip(),
        "port": port,
        "user": user,
        "password": decrypt_str(raw.get("smtp_password_enc", "")),
        "from_addr": from_addr,
        "from_name": raw.get("smtp_from_name", SITE_NAME).strip() or SITE_NAME,
        "use_tls": (raw.get("smtp_use_tls", "1") or "1") not in ("0", "false", "False", ""),
    }


# ---------------------------------------------------------------------------
# Low-level send
# ---------------------------------------------------------------------------

async def send_email(
    to: str,
    subject: str,
    html_body: str,
    text_body: str | None = None,
) -> None:
    """Send an email via the configured SMTP server. Raises RuntimeError on failure."""
    cfg = await get_email_config()
    if not cfg["host"] or not cfg["user"] or not cfg["password"] or not cfg["from_addr"]:
        raise RuntimeError("邮件服务未配置，请联系管理员")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{cfg['from_name']} <{cfg['from_addr']}>"
    msg["To"] = to
    msg.set_content(text_body or _strip_html(html_body))
    msg.add_alternative(html_body, subtype="html")

    port = cfg["port"]
    use_tls = cfg["use_tls"]

    # Port 465 → implicit SSL/TLS; port 587 → STARTTLS upgrade after connect.
    smtp_kwargs = {"hostname": cfg["host"], "port": port, "username": cfg["user"], "password": cfg["password"]}
    if port == 587:
        smtp_kwargs["start_tls"] = True
    else:
        smtp_kwargs["use_tls"] = use_tls

    try:
        await aiosmtplib.send(msg, timeout=30, **smtp_kwargs)
    except Exception as exc:
        logger.error("SMTP send failed to %s: %s", to, exc)
        raise RuntimeError(f"邮件发送失败: {exc}") from exc


def _strip_html(html: str) -> str:
    import re
    text = re.sub(r"<[^>]+>", "", html)
    return re.sub(r"\s+\n", "\n", text).strip()


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------

def _render_html(code: str, action_label: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN"><body style="margin:0;padding:24px;background:#f5f7fb;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#1f2937;">
  <div style="max-width:480px;margin:0 auto;background:#ffffff;border-radius:12px;overflow:hidden;box-shadow:0 4px 12px rgba(15,23,42,0.06);">
    <div style="background:{BRAND_COLOR};color:#ffffff;padding:20px 24px;font-size:18px;font-weight:600;">{SITE_NAME}</div>
    <div style="padding:28px 24px;line-height:1.7;font-size:15px;">
      <p style="margin:0 0 12px;">您好，</p>
      <p style="margin:0 0 18px;">您正在进行<strong>{action_label}</strong>操作。请使用以下验证码完成验证：</p>
      <div style="margin:24px 0;text-align:center;">
        <span style="display:inline-block;padding:14px 28px;background:#eef3ff;color:{BRAND_COLOR};font-size:28px;font-weight:700;letter-spacing:6px;border-radius:8px;">{code}</span>
      </div>
      <p style="margin:0 0 8px;color:#64748b;font-size:13px;">验证码 <strong>{CODE_TTL_MINUTES} 分钟</strong>内有效，请勿向他人泄露。</p>
      <p style="margin:0;color:#64748b;font-size:13px;">如非本人操作，请忽略此邮件。</p>
    </div>
    <div style="padding:14px 24px;background:#f9fafb;color:#94a3b8;font-size:12px;text-align:center;">此邮件由系统自动发送，请勿直接回复。</div>
  </div>
</body></html>"""


def _render_text(code: str, action_label: str) -> str:
    return (
        f"【{SITE_NAME}】\n\n"
        f"您正在进行{action_label}操作。\n"
        f"验证码：{code}\n"
        f"有效期 {CODE_TTL_MINUTES} 分钟，请勿向他人泄露。\n\n"
        f"如非本人操作，请忽略此邮件。"
    )


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

async def can_send_email(email: str, ip: str | None) -> tuple[bool, str]:
    """Cheap pre-check used before showing 'sending' UI."""
    async with get_db() as db:
        # Per-email cooldown: 60s
        async with db.execute(
            "SELECT COUNT(*) AS c FROM email_send_log "
            "WHERE identifier = ? AND sent_at >= datetime('now', '-60 seconds')",
            (email,),
        ) as cur:
            row = await cur.fetchone()
            if row and row["c"] > 0:
                return False, "请求过于频繁，请 60 秒后再试"

        # Per-email: 5 per hour
        async with db.execute(
            "SELECT COUNT(*) AS c FROM email_send_log "
            "WHERE identifier = ? AND sent_at >= datetime('now', '-1 hour')",
            (email,),
        ) as cur:
            row = await cur.fetchone()
            if row and row["c"] >= 5:
                return False, "该邮箱发送次数过多，请 1 小时后再试"

        # Per-email: 20 per day
        async with db.execute(
            "SELECT COUNT(*) AS c FROM email_send_log "
            "WHERE identifier = ? AND sent_at >= datetime('now', '-1 day')",
            (email,),
        ) as cur:
            row = await cur.fetchone()
            if row and row["c"] >= 20:
                return False, "该邮箱今日发送次数已达上限，请明天再试"

        # Per-IP: 5 per minute
        if ip:
            async with db.execute(
                "SELECT COUNT(*) AS c FROM email_send_log "
                "WHERE ip = ? AND sent_at >= datetime('now', '-1 minute')",
                (ip,),
            ) as cur:
                row = await cur.fetchone()
                if row and row["c"] >= 5:
                    return False, "当前网络发送过于频繁，请稍后再试"

    return True, ""


async def _enforce_send_quotas(email: str, ip: str | None) -> None:
    ok, reason = await can_send_email(email, ip)
    if not ok:
        raise RuntimeError(reason)


# ---------------------------------------------------------------------------
# High-level send
# ---------------------------------------------------------------------------

async def send_verification_code(
    email: str,
    code: str,
    purpose: str,
    ip: str | None = None,
) -> None:
    """Render the Chinese template, send the email, and log the send."""
    meta = _PURPOSE_META.get(purpose)
    if meta is None:
        raise RuntimeError(f"未知的验证用途: {purpose}")
    subject, action_label = meta

    # Safety net — caller should have already checked can_send_email().
    await _enforce_send_quotas(email, ip)

    html_body = _render_html(code, action_label)
    text_body = _render_text(code, action_label)

    await send_email(email, subject, html_body, text_body)

    async with get_db() as db:
        await db.execute(
            "INSERT INTO email_send_log (ip, identifier) VALUES (?, ?)",
            (ip, email),
        )
        await db.commit()
