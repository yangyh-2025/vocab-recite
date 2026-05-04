import io
import json
import logging
import traceback
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from database import get_db
from deps import get_client_ip, get_optional_user
from models import LookupRequest
from services.llm import lookup_word
from services.tasks import auto_check_and_claim
from services.tts import generate_tts_audio

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/lookup", tags=["lookup"])


DEFAULT_GUEST_DAILY_LIMIT = 30


def _today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


async def _safe_auto_check(user_id: int) -> None:
    try:
        await auto_check_and_claim(user_id)
    except Exception as exc:
        logger.warning("auto_check_and_claim failed for user=%s: %s", user_id, exc)


async def _guest_daily_limit() -> int:
    async with get_db() as db:
        async with db.execute(
            "SELECT value FROM settings WHERE key = ?",
            ("admin.guest_lookup_daily_limit",),
        ) as cur:
            row = await cur.fetchone()
    if row and row["value"]:
        try:
            return int(row["value"])
        except (TypeError, ValueError):
            pass
    return DEFAULT_GUEST_DAILY_LIMIT


async def _check_and_increment_guest(ip: str) -> None:
    """Raise 429 if the guest IP has exceeded today's lookup quota,
    otherwise increment the counter."""
    limit = await _guest_daily_limit()
    today = _today_utc()
    async with get_db() as db:
        async with db.execute(
            "SELECT count FROM guest_lookup_log WHERE ip = ? AND lookup_date = ?",
            (ip, today),
        ) as cur:
            row = await cur.fetchone()
        current = int(row["count"]) if row else 0
        if current >= limit:
            raise HTTPException(
                status_code=429,
                detail="今日免费查询次数已用完，请登录后继续",
            )
        await db.execute(
            """INSERT INTO guest_lookup_log (ip, lookup_date, count)
               VALUES (?, ?, 1)
               ON CONFLICT(ip, lookup_date) DO UPDATE SET count = count + 1""",
            (ip, today),
        )
        await db.commit()


async def _bump_user_lookup_count(user_id: int) -> None:
    async with get_db() as db:
        await db.execute(
            "UPDATE users SET lookup_count = lookup_count + 1 WHERE id = ?",
            (user_id,),
        )
        await db.commit()
    try:
        from services import daily_stats
        await daily_stats.incr_stat(user_id, "lookup_count")
    except Exception as exc:
        logger.warning("daily_stats lookup hook failed: %s", exc)


async def _record_lookup_history(
    user_id: int, phrase: str, source: Optional[str]
) -> None:
    """UPSERT into lookup_history + append a 'lookup' user_study_events row.

    Best-effort — failures are logged but never propagate so the lookup
    response is unaffected.
    """
    today = _today_utc()
    try:
        async with get_db() as db:
            await db.execute(
                """
                INSERT INTO lookup_history
                    (user_id, phrase, source, lookup_count, first_at, last_at)
                VALUES (?, ?, ?, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                ON CONFLICT(user_id, phrase) DO UPDATE SET
                    lookup_count = lookup_count + 1,
                    last_at = CURRENT_TIMESTAMP,
                    source = COALESCE(lookup_history.source, excluded.source)
                """,
                (user_id, phrase, source),
            )
            await db.commit()
    except Exception as exc:
        logger.warning(
            "lookup_history upsert failed user=%s phrase=%r: %s",
            user_id,
            phrase,
            exc,
        )

    try:
        payload = json.dumps(
            {"source": source} if source else {}, ensure_ascii=False
        )
        async with get_db() as db:
            await db.execute(
                """
                INSERT INTO user_study_events
                    (user_id, plan_date, word, event_type, payload)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, today, phrase, "lookup", payload),
            )
            await db.commit()
    except Exception as exc:
        logger.debug(
            "user_study_events lookup insert failed user=%s phrase=%r: %s",
            user_id,
            phrase,
            exc,
        )


async def _enforce_quota(
    request: Request, user: Optional[dict]
) -> Optional[int]:
    """Apply rate limits. Returns the user_id when authenticated, else None."""
    if user:
        return int(user["id"])
    ip = get_client_ip(request)
    await _check_and_increment_guest(ip)
    return None


def _plural_equals_phrase(result_json: dict, phrase: str) -> bool:
    """Return True when the LLM (or cached) inflections.plural matches the
    phrase itself, which is almost always a bad result we should discard."""
    if not isinstance(result_json, dict):
        return False
    inflections = result_json.get("inflections") or {}
    if not isinstance(inflections, dict):
        return False
    plural = (inflections.get("plural") or "").strip().lower()
    return bool(plural) and plural == phrase.lower()


async def _is_word_in_user_book(user_id: Optional[int], phrase: str) -> bool:
    """Return True when ``phrase`` already exists in this user's word bank.

    The word bank is backed by ``user_words`` (what wordApi.list/batchAdd
    operate on). We additionally surface SRS membership via user_study_cards
    so a word manually added to a study plan also reports as "已加入".
    """
    if user_id is None or not phrase:
        return False
    try:
        async with get_db() as db:
            async with db.execute(
                """
                SELECT 1
                FROM user_words
                WHERE user_id = ? AND LOWER(word) = LOWER(?)
                LIMIT 1
                """,
                (user_id, phrase),
            ) as cur:
                if await cur.fetchone():
                    return True
            async with db.execute(
                """
                SELECT 1
                FROM user_study_cards
                WHERE user_id = ? AND LOWER(word) = LOWER(?)
                LIMIT 1
                """,
                (user_id, phrase),
            ) as cur:
                if await cur.fetchone():
                    return True
    except Exception as exc:
        logger.debug(
            "in_user_book check failed user=%s phrase=%r: %s",
            user_id,
            phrase,
            exc,
        )
    return False


@router.post("")
async def lookup_endpoint(
    request: Request,
    body: LookupRequest,
    context: Optional[str] = Query(default=None, max_length=32),
    user: Optional[dict] = Depends(get_optional_user),
):
    phrase = body.phrase.strip().lower() if body.phrase else ""
    if not phrase:
        raise HTTPException(status_code=400, detail="查询内容不能为空")

    # Check cache first — cache hits MUST NOT consume quota.
    async with get_db() as db:
        async with db.execute(
            "SELECT result FROM lookup_cache WHERE phrase = ?", (phrase,)
        ) as cursor:
            row = await cursor.fetchone()
    if row and row["result"]:
        try:
            cached = json.loads(row["result"])
        except json.JSONDecodeError:
            cached = None
        if cached is not None:
            if _plural_equals_phrase(cached, phrase):
                logger.warning(
                    "Stale cache for %s has plural==phrase; refetching", phrase
                )
            else:
                logger.info(f"Cache hit for phrase: {phrase}")
                # Record history for authenticated users even on cache hits;
                # cache hits do NOT consume guest quota and do NOT bump user
                # lookup_count, but we still want the history signal.
                if user is not None:
                    try:
                        await _record_lookup_history(
                            int(user["id"]), phrase, context
                        )
                    except Exception as exc:
                        logger.debug(
                            "lookup_history (cache hit) failed: %s", exc
                        )
                cached_user_id = int(user["id"]) if user is not None else None
                cached["in_user_book"] = await _is_word_in_user_book(
                    cached_user_id, phrase
                )
                return cached

    # Cache miss (or stale) — now enforce quota and call the LLM.
    user_id = await _enforce_quota(request, user)

    try:
        result_text = await lookup_word(phrase)
    except Exception as e:
        logger.error(f"LLM查询失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=502, detail=f"LLM查询失败: {str(e)}")

    try:
        result_json = json.loads(result_text)
    except json.JSONDecodeError:
        logger.error(f"LLM返回非JSON: {result_text}")
        raise HTTPException(status_code=502, detail="LLM返回格式错误")

    inflections = result_json.get("inflections") or {}
    plural = (inflections.get("plural") or "").strip().lower()
    if plural and plural == phrase.lower():
        logger.warning("LLM returned plural==phrase for %s; clearing", phrase)
        inflections["plural"] = ""
        result_json["inflections"] = inflections

    # Save to cache (preserve existing audio_data if any).
    cache_payload = json.dumps(result_json, ensure_ascii=False)
    async with get_db() as db:
        await db.execute(
            """INSERT OR REPLACE INTO lookup_cache (phrase, result, audio_data)
               VALUES (?, ?,
                 COALESCE((SELECT audio_data FROM lookup_cache WHERE phrase = ?), NULL)
               )""",
            (phrase, cache_payload, phrase),
        )
        await db.commit()

    if user_id is not None:
        await _bump_user_lookup_count(user_id)
        await _record_lookup_history(user_id, phrase, context)
        await _safe_auto_check(user_id)

    result_json["in_user_book"] = await _is_word_in_user_book(user_id, phrase)
    return result_json


@router.get("/tts")
async def lookup_tts(
    request: Request,
    phrase: str = Query(..., min_length=1),
    user: Optional[dict] = Depends(get_optional_user),
):
    text = phrase.strip().lower()
    if not text:
        raise HTTPException(status_code=400, detail="查询内容不能为空")

    # Check cache first — cache hits MUST NOT consume quota.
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

    # Cache miss — enforce quota and generate.
    user_id = await _enforce_quota(request, user)

    try:
        audio_bytes = await generate_tts_audio(text)
    except Exception as e:
        logger.error(f"TTS生成失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"TTS生成失败: {str(e)}")

    # Save to cache (preserve existing result if any).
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

    if user_id is not None:
        await _bump_user_lookup_count(user_id)
        await _safe_auto_check(user_id)

    return StreamingResponse(
        io.BytesIO(audio_bytes),
        media_type="audio/wav",
        headers={
            "Content-Disposition": f"inline; filename=lookup_{text}.wav",
            "Content-Length": str(len(audio_bytes)),
        },
    )


_TTS_TEXT_MAX_LEN = 400


@router.get("/tts/text")
async def lookup_tts_text(
    request: Request,
    text: str = Query(..., min_length=1, max_length=_TTS_TEXT_MAX_LEN),
    user: Optional[dict] = Depends(get_optional_user),
):
    """Generic TTS for arbitrary text (example sentences, base forms, etc.).

    Cached in ``tts_audio_cache`` keyed by lowercased + trimmed text so cache
    hits across users. Quota is shared with /api/lookup so guests can't use
    this to bypass the daily limit.
    """
    key = text.strip().lower()
    if not key:
        raise HTTPException(status_code=400, detail="文本不能为空")
    if len(key) > _TTS_TEXT_MAX_LEN:
        raise HTTPException(status_code=400, detail="文本过长")

    # Check cache first — cache hits MUST NOT consume quota.
    async with get_db() as db:
        async with db.execute(
            "SELECT audio_data FROM tts_audio_cache WHERE text = ?",
            (key,),
        ) as cursor:
            row = await cursor.fetchone()
    if row and row["audio_data"]:
        logger.info(f"TTS text cache hit (len={len(key)})")
        audio_bytes = row["audio_data"]
        return StreamingResponse(
            io.BytesIO(audio_bytes),
            media_type="audio/wav",
            headers={
                "Content-Disposition": "inline; filename=tts.wav",
                "Content-Length": str(len(audio_bytes)),
            },
        )

    # Cache miss — enforce quota and generate.
    user_id = await _enforce_quota(request, user)

    try:
        audio_bytes = await generate_tts_audio(text)
    except Exception as e:
        logger.error(f"TTS文本生成失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"TTS生成失败: {str(e)}")

    try:
        async with get_db() as db:
            await db.execute(
                "INSERT OR REPLACE INTO tts_audio_cache (text, audio_data) VALUES (?, ?)",
                (key, audio_bytes),
            )
            await db.commit()
    except Exception as e:
        logger.error(f"TTS文本缓存保存失败: {e}")

    if user_id is not None:
        await _bump_user_lookup_count(user_id)

    return StreamingResponse(
        io.BytesIO(audio_bytes),
        media_type="audio/wav",
        headers={
            "Content-Disposition": "inline; filename=tts.wav",
            "Content-Length": str(len(audio_bytes)),
        },
    )
