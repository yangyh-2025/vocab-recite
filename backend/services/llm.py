import json
import httpx
from database import get_db


async def get_llm_config():
    async with get_db() as db:
        async with db.execute("SELECT key, value FROM settings WHERE key LIKE 'llm_%'") as cursor:
            rows = await cursor.fetchall()
            config = {row["key"]: row["value"] for row in rows}
    return config


async def chat_completion(system_prompt: str, user_prompt: str, temperature: float = 0.7) -> str:
    config = await get_llm_config()
    api_key = config.get("llm_api_key", "")
    base_url = config.get("llm_base_url", "")
    model = config.get("llm_model", "")

    if not api_key or not base_url or not model:
        raise ValueError("LLM配置不完整，请先在设置页面配置模型")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "stream": False,
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]


async def generate_article(words: list, word_count: int, genre: str, theme: str, level: str) -> str:
    system = "You are a skilled English writer. Write engaging, natural articles that incorporate given vocabulary words seamlessly."
    word_list = ", ".join(words)
    prompt = f"""请用以下单词写一篇英文文章：
单词: {word_list}
要求:
- 字数约{word_count}词
- 题材: {genre}
- 主题: {theme}
- 单词水平: {level}，文章难度应与该水平匹配
- 确保每个单词都自然融入文章语境中
- 文章要有标题，标题单独一行，以"标题："开头

请直接输出文章内容，不要额外解释。"""
    return await chat_completion(system, prompt, temperature=0.8)


async def translate_article(article: str, words: list) -> str:
    system = "You are a professional Chinese-English translator."
    word_list = ", ".join(words)
    prompt = f"""请将以下英文文章翻译成中文，要求:
- 忠实原文意思
- 语言流畅自然

文章:
{article}

请直接输出中文译文，不要额外解释。"""
    return await chat_completion(system, prompt, temperature=0.5)


async def process_tts_text(article: str) -> str:
    system = "You are a text processing assistant for speech synthesis."
    prompt = f"""请将以下英文文章转换为适合语音合成的朗读文本。

要求:
1. 保持英文原文完整，不要翻译成中文
2. 可以适当添加[停顿]、[吸气]等音频标签让朗读更自然生动
3. 仅输出要朗读的纯文本，不要有任何解释、说明或额外内容

文章:
{article}"""
    return await chat_completion(system, prompt, temperature=0.3)
