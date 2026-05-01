"""Image CAPTCHA generation and verification.

Stores 4-character alphanumeric challenges in ``captcha_sessions`` keyed by an
opaque session id. Image rendering uses Pillow with light anti-bot noise
(rotated glyphs, scatter dots, cross lines). Verification is single-use:
the session row is marked ``used=1`` atomically on the first valid match.

Toggled by the ``admin.captcha_enabled`` setting — when disabled, the public
API returns shaped stubs so the frontend flow stays uniform without prompting
the user to solve anything.
"""

from __future__ import annotations

import base64
import io
import logging
import random
import secrets
import string
from datetime import datetime, timedelta, timezone
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from database import get_db
from services.auth import generate_session_token

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CAPTCHA_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789abcdefghjkmnpqrstuvwxyz"
CAPTCHA_LENGTH = 4
CAPTCHA_TTL_MINUTES = 5
CAPTCHA_RATE_LIMIT_PER_MINUTE = 5
IMAGE_WIDTH = 120
IMAGE_HEIGHT = 40
DARK_PALETTE = [
    (20, 30, 80),
    (80, 20, 60),
    (10, 70, 40),
    (90, 50, 10),
    (60, 10, 90),
    (40, 40, 40),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _generate_code() -> str:
    return "".join(secrets.choice(CAPTCHA_ALPHABET) for _ in range(CAPTCHA_LENGTH))


def _load_font(size: int) -> ImageFont.ImageFont:
    for name in ("arial.ttf", "Arial.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def _render_image(code: str) -> bytes:
    image = Image.new("RGB", (IMAGE_WIDTH, IMAGE_HEIGHT), color=(255, 255, 255))
    draw = ImageDraw.Draw(image)
    font = _load_font(28)

    # Render each character on its own rotated layer so glyphs tilt independently.
    char_area = IMAGE_WIDTH // (CAPTCHA_LENGTH + 1)
    for idx, ch in enumerate(code):
        glyph = Image.new("RGBA", (char_area + 10, IMAGE_HEIGHT + 10), (255, 255, 255, 0))
        gdraw = ImageDraw.Draw(glyph)
        color = random.choice(DARK_PALETTE)
        gdraw.text((4, random.randint(0, 6)), ch, font=font, fill=color)
        rotated = glyph.rotate(random.uniform(-15, 15), resample=Image.BILINEAR, expand=False)
        x = (idx + 1) * char_area - char_area // 2 - 6
        y = (IMAGE_HEIGHT - rotated.height) // 2 + random.randint(-2, 2)
        image.paste(rotated, (x, y), rotated)

    # Noise dots.
    for _ in range(random.randint(30, 50)):
        xy = (random.randint(0, IMAGE_WIDTH - 1), random.randint(0, IMAGE_HEIGHT - 1))
        draw.point(xy, fill=random.choice(DARK_PALETTE))

    # Thin cross lines.
    for _ in range(random.randint(2, 3)):
        start = (random.randint(0, IMAGE_WIDTH), random.randint(0, IMAGE_HEIGHT))
        end = (random.randint(0, IMAGE_WIDTH), random.randint(0, IMAGE_HEIGHT))
        draw.line([start, end], fill=random.choice(DARK_PALETTE), width=1)

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _encode_data_uri(png_bytes: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def is_captcha_enabled() -> bool:
    """Read ``admin.captcha_enabled`` from settings. Default True if missing."""
    async with get_db() as db:
        async with db.execute(
            "SELECT value FROM settings WHERE key = ?", ("admin.captcha_enabled",)
        ) as cursor:
            row = await cursor.fetchone()
    if row is None:
        return True
    return str(row["value"]).strip() != "0"


async def create_captcha(ip: Optional[str] = None) -> dict:
    """Generate a fresh CAPTCHA challenge and persist it.

    Returns ``{'session_id': str, 'image_base64': str}``. When CAPTCHA is
    disabled at the admin layer, returns a stub with ``image_base64=''`` so
    the frontend flow remains uniform.
    """
    if not await is_captcha_enabled():
        return {"session_id": generate_session_token(24), "image_base64": ""}

    if ip:
        async with get_db() as db:
            async with db.execute(
                "SELECT COUNT(*) AS n FROM captcha_sessions "
                "WHERE ip = ? AND created_at >= datetime('now', '-60 seconds')",
                (ip,),
            ) as cursor:
                row = await cursor.fetchone()
                count = row["n"] if row else 0
        if count >= CAPTCHA_RATE_LIMIT_PER_MINUTE:
            logger.warning(f"CAPTCHA rate limit hit for ip={ip} count={count}")
            raise RuntimeError("请求过于频繁，请稍后再试")

    code = _generate_code()
    session_id = generate_session_token(24)
    expires_at = (_now() + timedelta(minutes=CAPTCHA_TTL_MINUTES)).isoformat()

    png_bytes = _render_image(code)
    image_base64 = _encode_data_uri(png_bytes)

    async with get_db() as db:
        await db.execute(
            "INSERT INTO captcha_sessions (session_id, code, ip, expires_at, used) "
            "VALUES (?, ?, ?, ?, 0)",
            (session_id, code, ip, expires_at),
        )
        await db.commit()

    logger.debug(f"Created captcha session={session_id[:10]}... ip={ip}")
    return {"session_id": session_id, "image_base64": image_base64}


async def verify_captcha(session_id: str, code: str, ip: Optional[str] = None) -> bool:
    """Verify ``code`` against ``session_id``. Single-use, case-insensitive.

    Returns True only when the row exists, has not been used, has not expired,
    and the code matches. The session is atomically marked used on success
    so a replay (or wrong-code attempt after the right one) cannot succeed.
    """
    if not await is_captcha_enabled():
        return True

    if not session_id or not code:
        return False

    now_iso = _now().isoformat()

    async with get_db() as db:
        async with db.execute(
            "SELECT id, code, expires_at, used FROM captcha_sessions WHERE session_id = ?",
            (session_id,),
        ) as cursor:
            row = await cursor.fetchone()

        if row is None:
            logger.debug(f"verify_captcha: session not found {session_id[:10]}")
            return False
        if row["used"]:
            logger.debug(f"verify_captcha: session already used {session_id[:10]}")
            return False
        if str(row["expires_at"]) <= now_iso:
            logger.debug(f"verify_captcha: session expired {session_id[:10]}")
            return False
        if str(row["code"]).strip().lower() != code.strip().lower():
            logger.debug(f"verify_captcha: code mismatch {session_id[:10]}")
            return False

        cursor = await db.execute(
            "UPDATE captcha_sessions SET used = 1 WHERE id = ? AND used = 0",
            (row["id"],),
        )
        await db.commit()
        if cursor.rowcount != 1:
            logger.debug(f"verify_captcha: race lost on UPDATE {session_id[:10]}")
            return False

    return True


async def cleanup_expired() -> int:
    """Delete expired or stale-used captcha rows. Returns count deleted."""
    now_iso = _now().isoformat()
    cutoff_iso = (_now() - timedelta(hours=1)).isoformat()
    async with get_db() as db:
        cursor = await db.execute(
            "DELETE FROM captcha_sessions "
            "WHERE expires_at < ? OR (used = 1 AND created_at < ?)",
            (now_iso, cutoff_iso),
        )
        deleted = cursor.rowcount or 0
        await db.commit()
    if deleted:
        logger.info(f"cleanup_expired: removed {deleted} captcha rows")
    return deleted


# Silence unused-import warnings for ``string`` in case future glyph tweaks
# need it; harmless at runtime.
_ = string
