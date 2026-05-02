import asyncio
import json
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from database import get_db
from deps import get_current_admin, get_current_user_or_admin
from models import CachePreloadRequest
from services.llm import lookup_word
from services.tts import generate_tts_audio

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/cache", tags=["cache"])


async def _get_cache_status(db, phrase: str) -> str:
    """Return 'none', 'text_only', or 'full'."""
    async with db.execute(
        "SELECT result, audio_data FROM lookup_cache WHERE phrase = ?", (phrase,)
    ) as cursor:
        row = await cursor.fetchone()
        if not row or not row["result"]:
            return "none"
        if row["audio_data"]:
            return "full"
        return "text_only"


async def _save_full_cache(db, phrase: str, result_text: str, audio_data: bytes) -> None:
    await db.execute(
        "INSERT OR REPLACE INTO lookup_cache (phrase, result, audio_data) VALUES (?, ?, ?)",
        (phrase, result_text, audio_data),
    )
    await db.commit()


async def _save_audio_only(db, phrase: str, audio_data: bytes) -> None:
    await db.execute(
        "UPDATE lookup_cache SET audio_data = ? WHERE phrase = ?",
        (audio_data, phrase),
    )
    await db.commit()


@router.post("/batch-preload")
async def batch_preload(
    request: CachePreloadRequest,
    user: dict = Depends(get_current_user_or_admin),
):
    words = list(
        dict.fromkeys(w.strip().lower() for w in request.words if w.strip())
    )

    if not words:

        async def empty_stream():
            yield f'data: {json.dumps({"done": True, "summary": {"total": 0, "skipped": 0, "cached": 0, "failed": 0}})}\n\n'

        return StreamingResponse(empty_stream(), media_type="text/event-stream")

    async with get_db() as db:
        none_words = []
        text_only_words = []
        full_words = []
        for word in words:
            status = await _get_cache_status(db, word)
            if status == "full":
                full_words.append(word)
            elif status == "text_only":
                text_only_words.append(word)
            else:
                none_words.append(word)

    async def event_stream():
        for word in full_words:
            yield f'data: {json.dumps({"phrase": word, "status": "skipped"})}\n\n'

        semaphore = asyncio.Semaphore(5)
        cached_count = 0
        failed_count = 0
        MAX_RETRIES = 3
        RETRY_DELAY = 2.0

        async def _is_retryable_error(msg: str) -> bool:
            """Only retry on timeout or network-like errors."""
            return "超时" in msg or "timeout" in msg.lower()

        async def process_text_and_audio(word: str):
            async with semaphore:
                try:
                    result_text = await asyncio.wait_for(lookup_word(word), timeout=45.0)
                    json.loads(result_text)
                except asyncio.TimeoutError:
                    logger.error(f"Cache preload text timeout for '{word}'")
                    return {"phrase": word, "status": "error", "message": "翻译请求超时（45秒）"}
                except Exception as e:
                    logger.error(f"Cache preload text failed for '{word}': {e}")
                    return {"phrase": word, "status": "error", "message": str(e)}

                try:
                    audio_data = await asyncio.wait_for(generate_tts_audio(word), timeout=30.0)
                except asyncio.TimeoutError:
                    logger.warning(f"Cache preload audio timeout for '{word}'")
                    return {"phrase": word, "status": "error", "message": "音频请求超时（30秒）"}
                except Exception as e:
                    logger.warning(f"Cache preload audio failed for '{word}': {e}")
                    return {"phrase": word, "status": "error", "message": f"翻译成功但音频生成失败: {e}"}

                try:
                    async with get_db() as db:
                        await _save_full_cache(db, word, result_text, audio_data)
                except Exception as e:
                    logger.error(f"Cache preload save failed for '{word}': {e}")
                    return {"phrase": word, "status": "error", "message": str(e)}

                return {"phrase": word, "status": "cached"}

        async def process_audio_only(word: str):
            async with semaphore:
                try:
                    audio_data = await asyncio.wait_for(generate_tts_audio(word), timeout=30.0)
                except asyncio.TimeoutError:
                    logger.warning(f"Cache preload audio timeout for '{word}'")
                    return {"phrase": word, "status": "error", "message": "音频请求超时（30秒）"}
                except Exception as e:
                    logger.warning(f"Cache preload audio failed for '{word}': {e}")
                    return {"phrase": word, "status": "error", "message": str(e)}

                try:
                    async with get_db() as db:
                        await _save_audio_only(db, word, audio_data)
                except Exception as e:
                    logger.error(f"Cache preload save audio failed for '{word}': {e}")
                    return {"phrase": word, "status": "error", "message": str(e)}

                return {"phrase": word, "status": "cached"}

        async def process_with_retry(word: str, processor):
            for attempt in range(1, MAX_RETRIES + 2):
                result = await processor(word)
                if result["status"] != "error":
                    return result
                msg = result.get("message", "")
                if await _is_retryable_error(msg) and attempt <= MAX_RETRIES:
                    logger.info(f"Retrying cache preload for '{word}' (attempt {attempt}/{MAX_RETRIES + 1})")
                    await asyncio.sleep(RETRY_DELAY)
                    continue
                return result
            return result

        all_words = [(w, process_text_and_audio) for w in none_words] + [(w, process_audio_only) for w in text_only_words]
        BATCH_SIZE = 50

        for i in range(0, len(all_words), BATCH_SIZE):
            batch = all_words[i:i + BATCH_SIZE]
            batch_num = i // BATCH_SIZE + 1
            total_batches = (len(all_words) + BATCH_SIZE - 1) // BATCH_SIZE
            logger.info(f"Cache preload batch {batch_num}/{total_batches} started ({len(batch)} words)")

            tasks = [asyncio.create_task(process_with_retry(w, p)) for w, p in batch]
            for completed in asyncio.as_completed(tasks):
                result = await completed
                if result["status"] == "cached":
                    cached_count += 1
                elif result["status"] == "error":
                    failed_count += 1
                yield f'data: {json.dumps(result)}\n\n'

            logger.info(f"Cache preload batch {batch_num}/{total_batches} completed")

        summary = {
            "total": len(words),
            "skipped": len(full_words),
            "cached": cached_count,
            "failed": failed_count,
        }
        yield f'data: {json.dumps({"done": True, "summary": summary})}\n\n'

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.delete("")
async def clear_lookup_cache(_: dict = Depends(get_current_admin)):
    """Wipe lookup_cache + tts_audio_cache so admins can force a re-warm."""
    async with get_db() as db:
        await db.execute("DELETE FROM lookup_cache")
        await db.execute("DELETE FROM tts_audio_cache")
        await db.commit()
    logger.info("Admin cleared lookup_cache + tts_audio_cache")
    return {"success": True}
