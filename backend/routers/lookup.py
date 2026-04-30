import json
import logging
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from database import get_db
from models import LookupRequest
from services.llm import lookup_word
from services.tts import generate_tts_audio
import io
import traceback

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/lookup", tags=["lookup"])


@router.post("")
async def lookup_endpoint(request: LookupRequest):
    phrase = request.phrase.strip().lower() if request.phrase else ""
    if not phrase:
        raise HTTPException(status_code=400, detail="查询内容不能为空")

    # Check cache first
    async with get_db() as db:
        async with db.execute(
            "SELECT result FROM lookup_cache WHERE phrase = ?", (phrase,)
        ) as cursor:
            row = await cursor.fetchone()
            if row and row["result"]:
                logger.info(f"Cache hit for phrase: {phrase}")
                try:
                    return json.loads(row["result"])
                except json.JSONDecodeError:
                    pass

    # Call LLM (stream=true internally for faster response)
    try:
        result_text = await lookup_word(phrase)
    except Exception as e:
        logger.error(f"LLM查询失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=502, detail=f"LLM查询失败: {str(e)}")

    # Validate JSON
    try:
        result_json = json.loads(result_text)
    except json.JSONDecodeError:
        logger.error(f"LLM返回非JSON: {result_text}")
        raise HTTPException(status_code=502, detail="LLM返回格式错误")

    # Save to cache (preserve existing audio_data if any)
    async with get_db() as db:
        await db.execute(
            """INSERT OR REPLACE INTO lookup_cache (phrase, result, audio_data)
               VALUES (?, ?,
                 COALESCE((SELECT audio_data FROM lookup_cache WHERE phrase = ?), NULL)
               )""",
            (phrase, result_text, phrase),
        )
        await db.commit()

    return result_json


@router.get("/tts")
async def lookup_tts(phrase: str = Query(..., min_length=1)):
    text = phrase.strip().lower()
    if not text:
        raise HTTPException(status_code=400, detail="查询内容不能为空")

    # Check cache first
    async with get_db() as db:
        async with db.execute(
            "SELECT audio_data FROM lookup_cache WHERE phrase = ? AND audio_data IS NOT NULL",
            (text,),
        ) as cursor:
            row = await cursor.fetchone()
            if row and row["audio_data"]:
                logger.info(f"TTS cache hit for phrase: {text}")
                audio_bytes = row["audio_data"]
                return StreamingResponse(
                    io.BytesIO(audio_bytes),
                    media_type="audio/wav",
                    headers={
                        "Content-Disposition": f"inline; filename=lookup_{text}.wav",
                        "Content-Length": str(len(audio_bytes)),
                    },
                )

    try:
        audio_bytes = await generate_tts_audio(text)
    except Exception as e:
        logger.error(f"TTS生成失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"TTS生成失败: {str(e)}")

    # Save to cache (preserve existing result if any)
    try:
        async with get_db() as db:
            await db.execute(
                """INSERT OR REPLACE INTO lookup_cache (phrase, result, audio_data)
                   VALUES (?,
                     COALESCE((SELECT result FROM lookup_cache WHERE phrase = ?), ?),
                     ?
                   )""",
                (text, text, f"TTS for {text}", audio_bytes),
            )
            await db.commit()
    except Exception as e:
        logger.error(f"TTS缓存保存失败: {e}")

    return StreamingResponse(
        io.BytesIO(audio_bytes),
        media_type="audio/wav",
        headers={
            "Content-Disposition": f"inline; filename=lookup_{text}.wav",
            "Content-Length": str(len(audio_bytes)),
        },
    )
