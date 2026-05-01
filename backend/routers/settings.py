"""Public settings endpoint, kept compatible with the legacy frontend.

Layer 0 transition: storage migrates to the ``admin.*`` namespace, but the
legacy ``GET /api/settings`` keeps returning bare keys (``llm_api_key`` etc.)
so the existing Settings page keeps working until Layer 2 ships the proper
admin route.  Layer 2 will replace this router with an admin-gated version.
"""

from fastapi import APIRouter
from database import get_db
from models import SettingsUpdate
from typing import List

router = APIRouter(prefix="/api/settings", tags=["settings"])

DEFAULT_SETTINGS = {
    "llm_api_key": "",
    "llm_base_url": "",
    "llm_model": "",
    "tts_api_key": "",
    "tts_base_url": "",
    "tts_model": "",
    "tts_voice": "Chloe",
}

TTS_VOICES = [
    {"id": "mimo_default", "name": "MiMo-默认", "lang": "中文", "gender": "女性"},
    {"id": "冰糖", "name": "冰糖", "lang": "中文", "gender": "女性"},
    {"id": "茉莉", "name": "茉莉", "lang": "中文", "gender": "女性"},
    {"id": "苏打", "name": "苏打", "lang": "中文", "gender": "男性"},
    {"id": "白桦", "name": "白桦", "lang": "中文", "gender": "男性"},
    {"id": "Mia", "name": "Mia", "lang": "英文", "gender": "女性"},
    {"id": "Chloe", "name": "Chloe", "lang": "英文", "gender": "女性"},
    {"id": "Milo", "name": "Milo", "lang": "英文", "gender": "男性"},
    {"id": "Dean", "name": "Dean", "lang": "英文", "gender": "男性"},
]


def _normalize_key(key: str) -> str:
    """Force every settings write through the canonical ``admin.`` namespace."""
    if key.startswith("admin."):
        return key
    if key.startswith("llm_") or key.startswith("tts_"):
        return f"admin.{key}"
    return f"admin.{key}"


def _strip_admin(key: str) -> str:
    return key[len("admin."):] if key.startswith("admin.") else key


@router.get("")
async def get_settings():
    async with get_db() as db:
        async with db.execute(
            "SELECT key, value FROM settings WHERE key LIKE 'admin.%'"
        ) as cursor:
            rows = await cursor.fetchall()
            stored = {_strip_admin(row["key"]): row["value"] for row in rows}
    result = dict(DEFAULT_SETTINGS)
    for k, v in stored.items():
        if k in DEFAULT_SETTINGS:
            result[k] = v
    return result


@router.put("")
async def update_settings(settings: List[SettingsUpdate]):
    async with get_db() as db:
        for s in settings:
            key = _normalize_key(s.key)
            await db.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, s.value),
            )
        await db.commit()
    return {"success": True}


@router.get("/tts-voices")
async def get_tts_voices():
    return TTS_VOICES
