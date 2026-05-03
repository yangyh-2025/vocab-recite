import logging

from fastapi import APIRouter, Depends

from database import get_db
from deps import get_current_admin

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/cache", tags=["cache"])


@router.delete("")
async def clear_lookup_cache(_: dict = Depends(get_current_admin)):
    """Wipe lookup_cache + tts_audio_cache so admins can force a re-warm."""
    async with get_db() as db:
        await db.execute("DELETE FROM lookup_cache")
        await db.execute("DELETE FROM tts_audio_cache")
        await db.commit()
    logger.info("Admin cleared lookup_cache + tts_audio_cache")
    return {"success": True}
