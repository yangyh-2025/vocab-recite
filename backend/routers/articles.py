import logging
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from database import get_db
from models import ArticleConfig, ArticleOut
from services.llm import generate_article, translate_article, process_tts_text, _compute_word_count
from services.tts import generate_tts_audio
import json
import io
import traceback

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/articles", tags=["articles"])


@router.post("/generate")
async def generate_article_endpoint(config: ArticleConfig):
    async with get_db() as db:
        placeholders = ",".join(["?"] * len(config.word_ids))
        async with db.execute(
            f"SELECT id, word FROM words WHERE id IN ({placeholders})",
            tuple(config.word_ids),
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

    try:
        audio_data = await generate_tts_audio(tts_prompt)
    except Exception as e:
        logger.error(f"TTS音频生成失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"TTS音频生成失败: {str(e)}")

    word_count_for_db = config.word_count
    if word_count_for_db is None:
        min_w, max_w = _compute_word_count(len(words))
        word_count_for_db = (min_w + max_w) // 2

    async with get_db() as db:
        cursor = await db.execute(
            """INSERT INTO articles
            (title, content, translation, word_ids, word_level, genre, theme, word_count, tts_prompt, tts_voice, audio_data)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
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
                audio_data,
            ),
        )
        article_id = cursor.lastrowid

        for word_id in config.word_ids:
            await db.execute(
                "UPDATE words SET gen_count = gen_count + 1 WHERE id = ?",
                (word_id,),
            )
        await db.commit()

    return {"id": article_id, "title": title}


@router.get("")
async def list_articles():
    async with get_db() as db:
        async with db.execute(
            "SELECT id, title, word_level, genre, theme, word_count, created_at FROM articles ORDER BY created_at DESC"
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]


@router.get("/{article_id}")
async def get_article(article_id: int):
    async with get_db() as db:
        async with db.execute(
            "SELECT * FROM articles WHERE id = ?", (article_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="文章不存在")

            article = dict(row)
            article.pop("audio_data", None)
            article["word_ids"] = json.loads(article["word_ids"])

            word_id_list = article["word_ids"]
            if word_id_list:
                placeholders = ",".join(["?"] * len(word_id_list))
                async with db.execute(
                    f"SELECT word FROM words WHERE id IN ({placeholders})",
                    tuple(word_id_list),
                ) as wc:
                    word_rows = await wc.fetchall()
                    article["words"] = [r["word"] for r in word_rows]
            else:
                article["words"] = []

            return article


@router.delete("/{article_id}")
async def delete_article(article_id: int):
    async with get_db() as db:
        async with db.execute(
            "SELECT id FROM articles WHERE id = ?", (article_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="文章不存在")

        await db.execute("DELETE FROM articles WHERE id = ?", (article_id,))
        await db.commit()
        return {"message": "删除成功"}


@router.get("/{article_id}/audio")
async def get_audio(article_id: int):
    async with get_db() as db:
        async with db.execute(
            "SELECT audio_data FROM articles WHERE id = ?", (article_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if not row or not row["audio_data"]:
                raise HTTPException(status_code=404, detail="音频不存在")

            audio_bytes = row["audio_data"]
            return StreamingResponse(
                io.BytesIO(audio_bytes),
                media_type="audio/wav",
                headers={
                    "Content-Disposition": f"inline; filename=article_{article_id}.wav",
                    "Content-Length": str(len(audio_bytes)),
                },
            )
