import asyncio
import json
import logging
import httpx
from database import get_db

logger = logging.getLogger(__name__)


_TRANSIENT_HTTPX_EXC = (
    httpx.ReadTimeout,
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.ReadError,
    httpx.RemoteProtocolError,
    httpx.WriteError,
)
_TRANSIENT_HTTP_STATUSES = {408, 429}
_RETRY_DELAYS = (0.5, 1.5, 4.0)


def _is_transient_llm_error(exc: BaseException) -> bool:
    """Return True if the given exception should trigger an LLM retry."""
    if isinstance(exc, _TRANSIENT_HTTPX_EXC):
        return True
    if isinstance(exc, asyncio.TimeoutError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        return status >= 500 or status in _TRANSIENT_HTTP_STATUSES
    return False


async def _with_retry(coro_factory, *, max_attempts: int = 3, base_delay: float = 0.5):
    """Run ``coro_factory()`` with exponential backoff on transient failures.

    ``coro_factory`` must be a zero-arg callable returning a fresh awaitable on
    each invocation (a single coroutine object cannot be awaited twice).
    """
    last_exc: BaseException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return await coro_factory()
        except BaseException as exc:  # noqa: BLE001 - we re-raise non-transient
            if not _is_transient_llm_error(exc) or attempt >= max_attempts:
                raise
            # Compute delay: prefer the canonical sequence with the default
            # base_delay; otherwise fall back to base_delay * 3**(attempt-1)
            # capped at 8.0s.
            if base_delay == 0.5 and attempt - 1 < len(_RETRY_DELAYS):
                delay = _RETRY_DELAYS[attempt - 1]
            else:
                delay = min(base_delay * (3 ** (attempt - 1)), 8.0)
            logger.warning(
                "llm: transient retry %d/%d after %s: %s",
                attempt,
                max_attempts,
                exc.__class__.__name__,
                exc,
            )
            last_exc = exc
            await asyncio.sleep(delay)
    # Defensive: loop should always either return or re-raise above.
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("_with_retry exited without result")


async def get_llm_config():
    """Read LLM config from the admin.* namespace.

    Returned dict uses bare keys (``llm_api_key``, ``llm_base_url``, ``llm_model``)
    to keep call-sites unchanged.
    """
    async with get_db() as db:
        async with db.execute(
            "SELECT key, value FROM settings WHERE key LIKE 'admin.llm_%'"
        ) as cursor:
            rows = await cursor.fetchall()
            config = {row["key"][len("admin."):]: row["value"] for row in rows}
    return config


async def chat_completion(system_prompt: str, user_prompt: str, temperature: float = 0.7) -> str:
    config = await get_llm_config()
    api_key = config.get("llm_api_key", "")
    base_url = config.get("llm_base_url", "").rstrip("/")
    model = config.get("llm_model", "")

    if not api_key or not base_url or not model:
        raise ValueError("LLM配置不完整，请先在管理后台配置模型")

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
    }

    logger.debug(f"LLM request payload: {json.dumps(payload, ensure_ascii=False)}")

    async def _attempt() -> str:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                # Retry on 5xx / 408 / 429; permanently fail otherwise.
                if _is_transient_llm_error(exc):
                    raise
                logger.error(f"LLM API error: status={exc.response.status_code}, body={exc.response.text}")
                raise RuntimeError(f"LLM API错误 ({exc.response.status_code}): {exc.response.text}") from exc
            data = response.json()
            return data["choices"][0]["message"]["content"]

    return await _with_retry(_attempt)


async def chat_completion_stream(system_prompt: str, user_prompt: str, temperature: float = 0.7):
    config = await get_llm_config()
    api_key = config.get("llm_api_key", "")
    base_url = config.get("llm_base_url", "").rstrip("/")
    model = config.get("llm_model", "")

    if not api_key or not base_url or not model:
        raise ValueError("LLM配置不完整，请先在管理后台配置模型")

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
        "stream": True,
    }

    logger.debug(f"LLM stream request payload: {json.dumps(payload, ensure_ascii=False)}")

    # Retry only the connection-establishment phase (open stream + verify
    # status). Once tokens start flowing, mid-stream errors propagate as-is.
    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        client = httpx.AsyncClient(timeout=120.0)
        stream_cm = client.stream("POST", f"{base_url}/chat/completions", headers=headers, json=payload)
        try:
            response = await stream_cm.__aenter__()
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                if _is_transient_llm_error(exc) and attempt < max_attempts:
                    await stream_cm.__aexit__(type(exc), exc, exc.__traceback__)
                    await client.aclose()
                    if attempt == 1:
                        delay = _RETRY_DELAYS[0]
                    elif attempt == 2:
                        delay = _RETRY_DELAYS[1]
                    else:
                        delay = _RETRY_DELAYS[2]
                    logger.warning(
                        "llm: transient retry %d/%d after %s: %s",
                        attempt,
                        max_attempts,
                        exc.__class__.__name__,
                        exc,
                    )
                    await asyncio.sleep(delay)
                    continue
                body = await exc.response.aread()
                body_text = body.decode("utf-8", errors="replace")
                logger.error(f"LLM stream API error: status={exc.response.status_code}, body={body_text}")
                await stream_cm.__aexit__(type(exc), exc, exc.__traceback__)
                await client.aclose()
                raise RuntimeError(f"LLM API错误 ({exc.response.status_code}): {body_text}") from exc
        except BaseException as exc:
            # Connection-level transient errors: close and retry.
            try:
                await stream_cm.__aexit__(type(exc), exc, exc.__traceback__)
            except BaseException:
                pass
            await client.aclose()
            if _is_transient_llm_error(exc) and attempt < max_attempts:
                delay = _RETRY_DELAYS[attempt - 1]
                logger.warning(
                    "llm: transient retry %d/%d after %s: %s",
                    attempt,
                    max_attempts,
                    exc.__class__.__name__,
                    exc,
                )
                await asyncio.sleep(delay)
                continue
            raise

        # Stream is open and status is OK — drain tokens without retry.
        try:
            async for line in response.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:]
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                    delta = chunk["choices"][0]["delta"]
                    content = delta.get("content", "")
                    if content:
                        yield content
                except (json.JSONDecodeError, KeyError, IndexError):
                    continue
        finally:
            try:
                await stream_cm.__aexit__(None, None, None)
            except BaseException:
                pass
            await client.aclose()
        return


LEVEL_CONSTRAINTS = {
    "小学": (
        "只允许使用小学英语考纲词汇（约800词）。"
        "严禁使用初中、高中或更高级别的词汇。"
        "句子必须简短，语法只能使用一般现在时、一般过去时和一般将来时。"
    ),
    "初中": (
        "只允许使用小学+初中英语考纲词汇（约2500词）。"
        "严禁使用高中、大学四级或更高级别的词汇。"
        "避免使用复杂从句和高级语法结构。"
    ),
    "高中": (
        "只允许使用小学+初中+高中英语考纲词汇（约3500词）。"
        "严禁使用大学四级、六级或更高级别的词汇。"
    ),
    "四级": (
        "只允许使用高中+大学英语四级考纲词汇（约4500词）。"
        "严禁使用六级、考研或更高级别的词汇。"
    ),
    "六级": (
        "只允许使用四级+大学英语六级考纲词汇（约5500词）。"
        "严禁使用考研、专四或更高级别的词汇。"
    ),
    "考研": (
        "只允许使用四六级+考研英语核心词汇范围。"
        "严禁使用专八、雅思、托福级别的超纲学术词汇。"
    ),
    "专四": (
        "只允许使用英语专业四级考纲词汇范围。"
        "严禁使用专八级别的超纲词汇。"
    ),
    "专八": (
        "只允许使用英语专业八级考纲词汇范围。"
    ),
    "雅思": (
        "只允许使用雅思核心词汇范围（IELTS band 5.5-7.5常用词）。"
        "避免使用过于生僻的学术词汇。"
    ),
    "托福": (
        "只允许使用托福核心词汇范围（TOEFL 80-110分常用词）。"
        "可以使用大学级别词汇，但避免过于冷僻的学术术语。"
    ),
}


def _compute_word_count(n: int) -> tuple[int, int]:
    target = max(50, n * 8)
    min_w = int(target * 0.85)
    max_w = int(target * 1.15)
    return min_w, max_w


async def generate_article(words: list, genre: str, theme: str, level: str) -> str:
    constraint = LEVEL_CONSTRAINTS.get(level, f"词汇难度应匹配{level}水平。")
    n = len(words)
    min_w, max_w = _compute_word_count(n)
    system = f"""You are a skilled English writer who specializes in writing exam-style compositions.

CRITICAL RULES:
1. You MUST write the ENTIRE article in English ONLY.
2. You are STRICTLY FORBIDDEN from using any Chinese characters or other non-English languages in the article.
3. VOCABULARY CONSTRAINT (STRICT): {constraint}
4. You MUST NOT use any word that exceeds the specified level syllabus. If a concept requires a higher-level word, find a simpler synonym or rephrase the sentence using allowed vocabulary.
5. After writing, mentally scan each sentence and replace any word that might be above the target level with a simpler alternative."""
    word_list = ", ".join(words)
    prompt = f"""Write an English article using the following words: {word_list}

Requirements:
- Genre: {genre}
- Theme range: {theme}
- Vocabulary level: {level}
- Word count: between {min_w} and {max_w} words. Keep it as short as possible while remaining a complete, coherent piece.
- STRICT vocabulary ceiling: Every single word in the article MUST be within the {level} syllabus. NO exceptions.
- If any required word itself seems above the {level} syllabus, still include it (it is the target word), but ensure ALL other surrounding words stay within level.

CRITICAL QUALITY REQUIREMENTS:
1. SPECIFIC ANGLE: The theme "{theme}" is only a broad range. You MUST choose a specific, concrete sub-topic or scenario within this range. Do NOT write a generic essay titled with the theme word itself. For example, if the theme is "科技", write about "My First Experience with a Smart Translator" or "How QR Codes Changed My Morning Routine" — NOT a broad essay titled "Technology".
2. EXAM-STYLE QUALITY: The article should read like an authentic exam composition at the {level} level — clear thesis, coherent structure (beginning-middle-end), natural transitions, and purposeful content. Avoid hollow, repetitive, or filler sentences.
3. ORGANIC WHOLE: The article must feel like one unified piece written by a single author with a clear intention. It must NOT read like a collection of unrelated sentences stitched together to accommodate vocabulary words. Every sentence should serve the central idea.
4. NATURAL INTEGRATION: Incorporate the target words naturally into the flow. If a target word cannot be naturally woven in without breaking coherence, you may omit it. Quality and fluency take priority over word coverage.
5. NO PADDING: Do not add unnecessary introductions, conclusions, or transitional phrases just to inflate word count. Be concise.

FORMAT CONSTRAINTS (STRICT):
- Output ONLY the plain English article body. Do NOT output a title.
- Do NOT use any markdown formatting such as **bold**, *italic*, # headings, or bullet lists.
- Do NOT wrap words in asterisks or other markers.
- The ENTIRE output must be in English ONLY. Do NOT include any Chinese or other languages.
- Do NOT include any self-check notes, lists of replaced words, or explanations at the end.

Output the article content directly. No extra explanations."""
    return await chat_completion(system, prompt, temperature=0.7)


async def generate_title(content: str, words: list[str]) -> str:
    """Generate a concise English title based on the article body and target words."""
    if not content or not content.strip():
        return "Today's Reading"
    word_list = ", ".join(words) if words else ""
    system = (
        "You are an expert copywriter who writes short, engaging English titles. "
        "Respond with ONLY the title text — no quotes, no markdown, no explanation."
    )
    prompt = f"""Read the following English article and write a concise, engaging title for it.

Target vocabulary words: {word_list}

Article:
{content.strip()}

Requirements:
- The title must be in English.
- Keep it under 60 characters.
- Make it catchy and relevant to the article's content.
- Output ONLY the title text. No quotes, no markdown, no extra explanation."""
    try:
        title = (await chat_completion(system, prompt, temperature=0.5)).strip()
        # Sanitize: strip common markdown/quotes LLM might still add.
        for prefix in ('"', "'", "Title:", "title:", "标题："):
            if title.startswith(prefix):
                title = title[len(prefix):].strip()
        for suffix in ('"', "'"):
            if title.endswith(suffix):
                title = title[:-len(suffix)].strip()
        return title or "Today's Reading"
    except Exception:
        return "Today's Reading"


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


async def lookup_word(phrase: str) -> str:
    system = """You are an expert English dictionary powered by AI. When given a word or phrase, provide a comprehensive, structured explanation.

CRITICAL RULES:
1. You MUST respond with a single valid JSON object. No markdown, no extra text before or after the JSON.
2. All explanations (meanings, notes) MUST be in Chinese. Example sentences are English with Chinese translations.
3. If the input is a phrase or idiom, treat it as a whole and explain its meaning as a phrase. Set is_base_form=true and leave inflections empty for phrases.
4. Be accurate and natural. Do not invent meanings.
5. Return ONLY the JSON. No code fences. No prose.
6. If the input is NOT a base form (verb past tense / past participle / third-person singular / present participle, noun plural, adjective/adverb comparative or superlative), set is_base_form=false, fill base_form with the lemma, and set morph_relation to one of: "过去式" / "过去分词" / "第三人称单数" / "现在分词" / "复数" / "比较级" / "最高级". Otherwise set is_base_form=true, base_form="" and morph_relation="".
7. inflections is filled ONLY when the entry IS a base form. Specifically:
   - Verbs (base form): provide third_person, past_tense, past_participle, present_participle.
   - Singular countable nouns: plural = the standard plural form (cat→cats, child→children, foot→feet).
   - Uncountable / mass nouns (information, advice, water): leave plural="".
   - Pluralia tantum input in singular shape (chopstick, trouser, scissor): plural = the conventional plural ("chopsticks", "trousers", "scissors"); base_form remains the input.
   - Adjectives/adverbs: comparative, superlative if applicable.
   - Use empty strings for fields that do not apply.
   - When is_base_form=false, return inflections as an empty object {}.
8. synonyms / antonyms / cognates each contain at most 6 single-word English entries. Empty array if none. Cognates means words sharing the same root (e.g., for "run": runner, runaway, outrun).
9. roots: 1-3 morphemes that compose the word, each with type one of "root" / "prefix" / "suffix". Use empty array if not applicable (e.g., simple monosyllabic words).
10. collocations: provide 4-8 common English collocations with Chinese gloss. Empty array if truly none.
11. examples: 2-3 example sentences in English with Chinese translations.
12. NEVER set inflections.plural equal to the input phrase. If you cannot confidently produce a different plural form, leave it as "".
   - Example: chopstick → inflections.plural = "chopsticks"
   - Example: information → inflections.plural = ""
   - Example: child → inflections.plural = "children"
   - Example: sheep → inflections.plural = "sheep" (irreducible exception; identical form is acceptable only for true unchanging plurals)

Required JSON structure:
{
  "phrase": "original word or phrase",
  "phonetic": "phonetic symbol",
  "is_base_form": true,
  "base_form": "",
  "morph_relation": "",
  "definitions": [
    {"pos": "n.", "meaning": "中文释义"},
    {"pos": "v.", "meaning": "中文释义"}
  ],
  "inflections": {
    "third_person": "",
    "past_tense": "",
    "past_participle": "",
    "present_participle": "",
    "plural": "",
    "comparative": "",
    "superlative": ""
  },
  "synonyms": ["word1", "word2"],
  "antonyms": ["word1", "word2"],
  "roots": [
    {"part": "morpheme", "type": "root", "meaning": "中文含义"}
  ],
  "cognates": ["related1", "related2"],
  "collocations": [
    {"phrase": "collocation or phrase", "meaning": "中文意思"}
  ],
  "examples": [
    {"en": "English example sentence", "cn": "中文翻译"}
  ],
  "note": "用法说明或常见搭配提示，没有则留空字符串"
}"""
    prompt = f'Explain the word/phrase: "{phrase}"'
    chunks = []
    async for chunk in chat_completion_stream(system, prompt, temperature=0.3):
        chunks.append(chunk)
    return "".join(chunks)


async def process_tts_text(article: str) -> str:
    system = """You are a text processing assistant for speech synthesis (TTS).

CRITICAL RULES:
1. The input article is in English. You MUST keep it in English ONLY.
2. You are STRICTLY FORBIDDEN from translating any content into Chinese or adding any Chinese text.
3. Only add TSS markup tags like [pause], [breath] to make speech more natural.
4. Output only the plain reading text. No explanations, no notes, no extra content."""
    prompt = f"""Convert the following English article into a reading text suitable for speech synthesis.

Requirements:
1. Keep the original English text completely intact. Do NOT translate into Chinese.
2. You may add [pause], [breath] or other TTS tags to make the reading more natural and expressive.
3. Output ONLY the plain text to be read aloud. No explanations, no notes, no extra content of any kind.

Article:
{article}"""
    return await chat_completion(system, prompt, temperature=0.3)
