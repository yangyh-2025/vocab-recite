from fastapi import APIRouter
from database import get_db
from models import SettingsOut, SettingsUpdate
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


@router.get("")
async def get_settings():
    async with get_db() as db:
        async with db.execute("SELECT key, value FROM settings") as cursor:
            rows = await cursor.fetchall()
            result = dict(DEFAULT_SETTINGS)
            result.update({row["key"]: row["value"] for row in rows})
            return result


@router.put("")
async def update_settings(settings: List[SettingsUpdate]):
    async with get_db() as db:
        for s in settings:
            await db.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (s.key, s.value),
            )
        await db.commit()
    return {"success": True}


@router.get("/tts-voices")
async def get_tts_voices():
    return TTS_VOICES
