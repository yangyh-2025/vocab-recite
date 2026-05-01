import asyncio
import base64
import io
import logging
import numpy as np
import soundfile as sf
from openai import AsyncOpenAI
from database import get_db

logger = logging.getLogger(__name__)


async def get_tts_config():
    """Read TTS config (with fallback to LLM keys) from the admin.* namespace."""
    async with get_db() as db:
        async with db.execute(
            "SELECT key, value FROM settings "
            "WHERE key LIKE 'admin.tts_%' OR key LIKE 'admin.llm_%'"
        ) as cursor:
            rows = await cursor.fetchall()
            config = {row["key"][len("admin."):]: row["value"] for row in rows}

    tts_api_key = config.get("tts_api_key", "")
    tts_base_url = config.get("tts_base_url", "")
    tts_model = config.get("tts_model", "")
    tts_voice = config.get("tts_voice", "Chloe")

    if not tts_api_key:
        tts_api_key = config.get("llm_api_key", "")
    if not tts_base_url:
        tts_base_url = config.get("llm_base_url", "")
    if not tts_model:
        tts_model = config.get("llm_model", "")

    return {
        "api_key": tts_api_key,
        "base_url": tts_base_url,
        "model": tts_model,
        "voice": tts_voice,
    }


async def generate_tts_audio(processed_text: str) -> bytes:
    config = await get_tts_config()
    api_key = config["api_key"]
    base_url = config["base_url"]
    model = config["model"]
    voice = config["voice"]

    if not api_key or not base_url or not model:
        raise ValueError("TTS配置不完整，请先在管理后台配置模型")

    client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    try:
        completion = await asyncio.wait_for(
            client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "user", "content": "甜美、清亮、女声、英文、语速偏快"},
                    {"role": "assistant", "content": processed_text},
                ],
                audio={"format": "pcm16", "voice": voice},
                stream=True,
            ),
            timeout=15.0,
        )
    except asyncio.TimeoutError:
        await client.close()
        raise RuntimeError("TTS 请求连接超时（15秒）")
    except Exception as e:
        await client.close()
        raise RuntimeError(f"TTS 请求发送失败: {e}") from e

    chunks = []
    chunk_timeout = 10.0
    max_chunks = 10000

    try:
        for _ in range(max_chunks):
            try:
                chunk = await asyncio.wait_for(completion.__anext__(), timeout=chunk_timeout)
            except StopAsyncIteration:
                break

            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            audio = getattr(delta, "audio", None)
            if audio and isinstance(audio, dict) and "data" in audio:
                pcm_bytes = base64.b64decode(audio["data"])
                chunks.append(pcm_bytes)
        else:
            raise RuntimeError("TTS 音频流 chunk 数量超过限制")
    except asyncio.TimeoutError:
        raise RuntimeError(f"TTS 音频流读取超时：单个数据块超过{chunk_timeout}秒未返回")
    finally:
        try:
            await completion.close()
        except Exception:
            pass
        try:
            await client.close()
        except Exception:
            pass

    if not chunks:
        raise ValueError("未收到TTS音频数据")

    all_pcm = b"".join(chunks)
    np_pcm = np.frombuffer(all_pcm, dtype=np.int16).astype(np.float32) / 32768.0

    buffer = io.BytesIO()
    sf.write(buffer, np_pcm, samplerate=24000, format="WAV")
    buffer.seek(0)
    return buffer.read()
