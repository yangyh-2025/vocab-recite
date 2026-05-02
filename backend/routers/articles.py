import json
import logging
import os
import traceback

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from database import AUDIO_DIR, get_db
from deps import get_current_user, require_member
from models import ArticleConfig
from services.llm import (
    _compute_word_count,
    generate_article,
    process_tts_text,
    translate_article,
)
from services.tasks import auto_check_and_claim
from services.tts import generate_tts_audio

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/articles", tags=["articles"])


async def _safe_auto_check(user_id: int) -> None:
    try:
        await auto_check_and_claim(user_id)
    except Exception as exc:
        logger.warning("auto_check_and_claim failed for user=%s: %s", user_id, exc)


def _audio_path_for(article_id: int) -> str:
    return os.path.join(AUDIO_DIR, f"{article_id}.wav")


@router.post("/generate")
async def generate_article_endpoint(
    config: ArticleConfig,
    user: dict = Depends(require_member),
):
    user_id = user["id"]

    if not config.word_ids:
        raise HTTPException(status_code=400, detail="未选择单词")

    async with get_db() as db:
        placeholders = ",".join(["?"] * len(config.word_ids))
        async with db.execute(
            f"SELECT id, word FROM user_words "
            f"WHERE user_id = ? AND id IN ({placeholders})",
            (user_id, *config.word_ids),
        ) as cursor:
            rows = await cursor.fetchall()
            words = [row["word"] for row in rows]

    if not words:
        raise HTTPException(status_code=400, detail="未找到选中的单词")

    try:
        article_text = await generate_article(
            words, config.genre, config.theme, config.word_level
        )
    except Exception as e:
        logger.error(f"文章生成失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"文章生成失败: {str(e)}")

    lines = article_text.strip().split("\n")
    title = "未命名文章"
    if lines and lines[0].startswith("标题："):
        title = lines[0].replace("标题：", "").strip()
        content = "\n".join(lines[1:]).strip()
    else:
        content = article_text

    try:
        translation = await translate_article(content, words)
    except Exception as e:
        logger.error(f"翻译失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"翻译失败: {str(e)}")

    try:
        tts_prompt = await process_tts_text(content)
    except Exception as e:
        logger.error(f"TTS加工失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"TTS加工失败: {str(e)}")

    word_count_for_db = config.word_count
    if word_count_for_db is None:
        min_w, max_w = _compute_word_count(len(words))
        word_count_for_db = (min_w + max_w) // 2

    # Persist the article (and translation) FIRST with audio_pending=1, so a
    # later TTS failure does not lose the article. We fill audio_path/pending
    # after a successful TTS run below.
    async with get_db() as db:
        cursor = await db.execute(
            """INSERT INTO user_articles
            (user_id, title, content, translation, word_ids, word_level,
             genre, theme, word_count, tts_prompt, tts_voice, audio_path,
             audio_pending)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id,
                title,
                content,
                translation,
                json.dumps(config.word_ids),
                config.word_level,
                config.genre,
                config.theme,
                word_count_for_db,
                tts_prompt,
                "Chloe",
                None,
                1,
            ),
        )
        article_id = cursor.lastrowid

        for word_id in config.word_ids:
            await db.execute(
                "UPDATE user_words SET gen_count = gen_count + 1 "
                "WHERE user_id = ? AND id = ?",
                (user_id, word_id),
            )

        await db.execute(
            "UPDATE users SET generation_count = generation_count + 1 WHERE id = ?",
            (user_id,),
        )
        await db.commit()

    # Try TTS. Failures are NON-FATAL: the article is already saved and we
    # surface the failure to the client via audio_pending=True.
    audio_pending = True
    try:
        audio_data = await generate_tts_audio(tts_prompt)
        os.makedirs(AUDIO_DIR, exist_ok=True)
        with open(_audio_path_for(article_id), "wb") as fh:
            fh.write(audio_data)
        audio_rel = f"audio/{article_id}.wav"
        async with get_db() as db:
            await db.execute(
                "UPDATE user_articles SET audio_path = ?, audio_pending = 0 "
                "WHERE id = ?",
                (audio_rel, article_id),
            )
            await db.commit()
        audio_pending = False
    except Exception as exc:
        logger.warning(
            "article %d TTS failed: %s — saving without audio",
            article_id,
            exc,
        )
        # Leave audio_pending=1, audio_path=NULL in the DB.

    try:
        from services import daily_stats
        await daily_stats.incr_stat(user_id, "article_generated")
    except Exception as exc:
        logger.warning("daily_stats article_generated hook failed: %s", exc)

    await _safe_auto_check(user_id)

    return {"id": article_id, "title": title, "audio_pending": audio_pending}


@router.get("")
async def list_articles(user: dict = Depends(get_current_user)):
    user_id = user["id"]
    async with get_db() as db:
        async with db.execute(
            "SELECT id, title, word_level, genre, theme, word_count, created_at "
            "FROM user_articles WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]


@router.get("/{article_id}")
async def get_article(article_id: int, user: dict = Depends(get_current_user)):
    user_id = user["id"]
    async with get_db() as db:
        async with db.execute(
            "SELECT * FROM user_articles WHERE id = ? AND user_id = ?",
            (article_id, user_id),
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="文章不存在")

            article = dict(row)
            try:
                article["word_ids"] = json.loads(article["word_ids"]) if article.get("word_ids") else []
            except (TypeError, json.JSONDecodeError):
                article["word_ids"] = []

            word_id_list = article["word_ids"]
            if word_id_list:
                placeholders = ",".join(["?"] * len(word_id_list))
                async with db.execute(
                    f"SELECT word FROM user_words "
                    f"WHERE user_id = ? AND id IN ({placeholders})",
                    (user_id, *word_id_list),
                ) as wc:
                    word_rows = await wc.fetchall()
                    article["words"] = [r["word"] for r in word_rows]
            else:
                article["words"] = []

            return article


@router.delete("/{article_id}")
async def delete_article(article_id: int, user: dict = Depends(get_current_user)):
    user_id = user["id"]
    async with get_db() as db:
        async with db.execute(
            "SELECT id FROM user_articles WHERE id = ? AND user_id = ?",
            (article_id, user_id),
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="文章不存在")

        await db.execute(
            "DELETE FROM user_articles WHERE id = ? AND user_id = ?",
            (article_id, user_id),
        )
        await db.commit()

    audio_file = _audio_path_for(article_id)
    if os.path.exists(audio_file):
        try:
            os.remove(audio_file)
        except OSError as exc:
            logger.warning("Failed to delete audio file %s: %s", audio_file, exc)

    return {"message": "删除成功"}


@router.get("/{article_id}/audio")
async def get_audio(article_id: int, user: dict = Depends(get_current_user)):
    user_id = user["id"]
    async with get_db() as db:
        async with db.execute(
            "SELECT id FROM user_articles WHERE id = ? AND user_id = ?",
            (article_id, user_id),
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="音频不存在")

    audio_file = _audio_path_for(article_id)
    if not os.path.exists(audio_file):
        raise HTTPException(status_code=404, detail="音频不存在")

    return FileResponse(
        audio_file,
        media_type="audio/wav",
        filename=f"article_{article_id}.wav",
        headers={"Content-Disposition": f"inline; filename=article_{article_id}.wav"},
    )


@router.post("/{article_id}/track-read")
async def track_read(article_id: int, user: dict = Depends(get_current_user)):
    user_id = user["id"]
    async with get_db() as db:
        async with db.execute(
            "SELECT user_id FROM user_articles WHERE id = ?",
            (article_id,),
        ) as cursor:
            row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="文章不存在")
    if int(row["user_id"]) != int(user_id):
        raise HTTPException(status_code=403, detail="无权访问")

    from services import daily_stats
    if await daily_stats.already_incremented_today(user_id, "article_read"):
        return {"tracked": False, "reason": "already_today"}

    try:
        await daily_stats.incr_stat(user_id, "article_read")
    except Exception as exc:
        logger.warning("daily_stats article_read hook failed: %s", exc)
        return {"tracked": False, "reason": "error"}

    return {"tracked": True}
