"""TTSWarmer sub-agent.

Renders the article's body into a TTS audio file and stores it under the
shared ``data/audio`` directory using the same convention as
``routers/articles.py`` — ``daily_<article_id>.wav`` so it can't collide with
user-articles ids.

On any failure the function returns ``False`` and leaves
``daily_agent_articles.audio_pending=1`` — the orchestrator records the
event but does not raise.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Optional

from database import AUDIO_DIR, get_db
from services.tts import generate_tts_audio

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT_SECONDS = 60.0


def _dynamic_timeout(body: str) -> float:
    # 基线 30s + 每字 0.05s,夹在 [60, 180]
    return max(60.0, min(180.0, 30.0 + len(body) * 0.05))


def _audio_path_for(article_id: int) -> str:
    return os.path.join(AUDIO_DIR, f"daily_{article_id}.wav")


async def warm(article_id: int, content: str, voice: Optional[str] = None) -> bool:
    """Render TTS for ``content`` and persist to ``daily_agent_articles``.

    The ``voice`` parameter is accepted for API compatibility with the
    spec; the underlying ``generate_tts_audio`` reads its voice from the
    ``admin.tts_voice`` setting and currently does not take a per-call
    override. We keep the parameter so future TTS plumbing can wire it
    through without changing call sites.
    """
    if not content or not content.strip():
        logger.warning("warmer_tts: empty content for article=%s — skipping", article_id)
        return False

    # 长文章 TTS 推理时间随字数线性增长
    timeout_seconds = _dynamic_timeout(content)
    try:
        audio_data = await asyncio.wait_for(
            generate_tts_audio(content),
            timeout=timeout_seconds,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "warmer_tts: TTS generation timeout for article=%s after %.1fs",
            article_id,
            timeout_seconds,
        )
        return False
    except Exception as exc:
        logger.warning("warmer_tts: TTS generation failed for article=%s: %s", article_id, exc)
        return False

    try:
        os.makedirs(AUDIO_DIR, exist_ok=True)
        path = _audio_path_for(article_id)
        with open(path, "wb") as fh:
            fh.write(audio_data)
        audio_rel = f"audio/daily_{article_id}.wav"
        async with get_db() as db:
            await db.execute(
                "UPDATE daily_agent_articles "
                "SET audio_path = ?, audio_pending = 0 "
                "WHERE id = ?",
                (audio_rel, article_id),
            )
            await db.commit()
    except Exception as exc:
        logger.warning("warmer_tts: persisting audio failed for article=%s: %s", article_id, exc)
        return False

    return True


__all__ = ["warm"]
