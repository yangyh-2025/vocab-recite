"""ArticleAuthor sub-agent.

Two coroutines:
* :func:`write` — initial article draft for today's word list.
* :func:`rewrite` — single follow-up pass when the LintGuard rejects.

Both reuse the existing prompt structure from ``services.llm.generate_article``
so the output shape (``标题：…`` first line, English body) matches the rest
of the app.

If the LLM environment is not configured, both raise ``RuntimeError`` whose
message starts with ``LLM_UNAVAILABLE: `` — the orchestrator's degrade
contract relies on that prefix to mark ``degraded=3``.
"""

from __future__ import annotations

import logging
from typing import Iterable

from database import get_db
from services.agent.types import ArticleDraft, LintIssue, ProfileSnapshot
from services.llm import LEVEL_CONSTRAINTS, chat_completion

logger = logging.getLogger(__name__)

# Map agent prefer_level (CEFR-ish) → existing LLM constraint key.
_LEVEL_MAP = {
    "A1": "小学",
    "A2": "小学",
    "B1": "初中",
    "B2": "高中",
    "C1": "六级",
    "C2": "考研",
}

# Default voice — matches existing user-articles default.
_DEFAULT_VOICE = "Chloe"

_DEFAULT_GENRE = "记叙文"
_DEFAULT_THEME = "日常生活"


def _resolve_level(prefer_level: str | None) -> tuple[str, str]:
    """Return (level_label, level_constraint_text)."""
    if not prefer_level:
        prefer_level = "B1"
    label = _LEVEL_MAP.get(prefer_level.upper(), prefer_level)
    constraint = LEVEL_CONSTRAINTS.get(
        label, f"词汇难度应匹配{label}水平。"
    )
    return label, constraint


def _compute_word_count_bounds(n: int) -> tuple[int, int]:
    target = max(50, n * 30)
    return int(target * 0.85), int(target * 1.15)


def _format_blacklist(topic_blacklist: Iterable[str]) -> str:
    items = [t for t in (topic_blacklist or []) if t]
    if not items:
        return "无"
    return "、".join(items)


async def _recent_topics(user_id: int, days: int = 5) -> list[str]:
    """Return distinct themes (or titles) the user has been served in the last ``days``."""
    sql = (
        "SELECT theme, title FROM daily_agent_articles "
        "WHERE user_id = ? AND created_at > datetime('now', ?) "
        "ORDER BY created_at DESC LIMIT 10"
    )
    seen: set[str] = set()
    result: list[str] = []
    try:
        async with get_db() as db:
            async with db.execute(sql, (user_id, f"-{int(days)} days")) as cur:
                rows = await cur.fetchall()
        for r in rows:
            t = (r["theme"] or "").strip() or (r["title"] or "").strip()
            if t and t not in seen:
                seen.add(t)
                result.append(t)
    except Exception as exc:
        logger.warning("author_article: recent_topics failed user=%s: %s", user_id, exc)
    return result


def _is_llm_unavailable(exc: Exception) -> bool:
    msg = str(exc)
    needles = ("LLM配置不完整", "LLM API错误", "Connection", "timeout")
    return any(n in msg for n in needles)


def _split_title_body(article_text: str) -> tuple[str, str]:
    text = (article_text or "").strip()
    if not text:
        return "Today's Reading", ""
    lines = text.split("\n")
    if lines and lines[0].startswith("标题："):
        return lines[0].replace("标题：", "").strip() or "Today's Reading", "\n".join(lines[1:]).strip()
    if lines and lines[0].lower().startswith("title:"):
        return lines[0].split(":", 1)[1].strip() or "Today's Reading", "\n".join(lines[1:]).strip()
    # No explicit title — use first sentence as title.
    first = lines[0].strip()
    return (first[:60] if first else "Today's Reading"), text


async def _generate_translation(content: str, words: list[str]) -> str:
    try:
        from services.llm import translate_article

        return await translate_article(content, words)
    except Exception as exc:
        logger.warning("author_article: translation failed: %s", exc)
        return ""


async def write(
    user_id: int,
    words: list[str],
    profile: ProfileSnapshot,
    topic_blacklist: list[str],
    prefer_level: str,
) -> ArticleDraft:
    """Compose today's article draft."""
    if not words:
        words = []  # safe — produces a short article

    label, constraint = _resolve_level(prefer_level)
    min_w, max_w = _compute_word_count_bounds(len(words))
    blacklist_text = _format_blacklist(topic_blacklist)
    recent = await _recent_topics(user_id, days=5)
    recent_text = "、".join(recent) if recent else "无"
    word_list = ", ".join(words) if words else "(any common topic words)"

    system = f"""You are a skilled English writer who specializes in writing exam-style compositions.

CRITICAL RULES:
1. You MUST write the ENTIRE article in English ONLY.
2. You are STRICTLY FORBIDDEN from using any Chinese characters or other non-English languages in the article body.
3. VOCABULARY CONSTRAINT (STRICT): {constraint}
4. You MUST NOT use any word that exceeds the specified level syllabus.
5. Avoid topics in the user's blacklist.
6. Do NOT output a title.
7. Do NOT use markdown formatting such as **bold**, *italic*, or # headings."""

    prompt = f"""Write an English article that incorporates AT LEAST 80% of these target words: {word_list}

Requirements:
- Genre: {_DEFAULT_GENRE}
- Theme range: {_DEFAULT_THEME}
- Vocabulary level: {label}
- Word count: between {min_w} and {max_w} words.
- Topic blacklist (DO NOT WRITE ABOUT): {blacklist_text}
- 近期写过的主题(尽量避免重复): {recent_text}
- Sentence length should suit the {label} level (shorter for lower levels).
- The article must read like one unified piece, not a stitched list of sentences.

FORMAT CONSTRAINTS (STRICT):
- Output ONLY the plain English article body. Do NOT output a title.
- Do NOT use any markdown formatting such as **bold**, *italic*, # headings, or bullet lists.
- Do NOT wrap words in asterisks or other markers.
- The ENTIRE output must be in English ONLY. No Chinese.
- Output the article content directly. No explanations."""

    try:
        article_text = await chat_completion(system, prompt, temperature=0.7)
    except Exception as exc:
        if _is_llm_unavailable(exc):
            raise RuntimeError(f"LLM_UNAVAILABLE: {exc}") from exc
        raise

    content = (article_text or "").strip()
    translation = await _generate_translation(content, words)

    # Estimate which target words actually appear (case-insensitive).
    body_lower = content.lower()
    covered = [w for w in words if w and w.lower() in body_lower]

    draft = ArticleDraft(
        title="",
        content=content,
        translation=translation,
        words=covered,
        genre=_DEFAULT_GENRE,
        theme=_DEFAULT_THEME,
        word_level=label,
        tts_voice=_DEFAULT_VOICE,
        raw_response=article_text,
    )
    return draft


async def rewrite(draft: ArticleDraft, issues: list[LintIssue]) -> ArticleDraft:
    """Single rewrite pass driven by lint feedback."""
    if not issues:
        return draft

    issue_lines: list[str] = []
    for it in issues:
        if isinstance(it, LintIssue):
            issue_lines.append(f"- [{it.severity}] {it.rule}: {it.message}")
        else:
            issue_lines.append(f"- {it}")
    issue_text = "\n".join(issue_lines) or "(no specific issues provided)"

    label, constraint = _resolve_level(draft.word_level)
    target_words = ", ".join(draft.words) if draft.words else "(keep the prior target words)"

    system = f"""You are revising a previously-generated English study article.
The lint guard rejected it. Fix every issue while keeping the same theme and target vocabulary.
{constraint}

CRITICAL RULES:
1. The ENTIRE output must be in English ONLY.
2. Do NOT output a title.
3. Do NOT use markdown formatting such as **bold**, *italic*, or # headings.
4. No explanations, no Chinese in the body."""

    prompt = f"""Original article:
{draft.content}

Lint issues to fix:
{issue_text}

Target words to keep covered (≥80%): {target_words}
Vocabulary level: {label}

Rewrite the article addressing every lint issue above.

FORMAT CONSTRAINTS (STRICT):
- Output ONLY the plain English article body. Do NOT output a title.
- Do NOT use any markdown formatting such as **bold**, *italic*, # headings, or bullet lists.
- Do NOT wrap words in asterisks or other markers."""

    try:
        new_text = await chat_completion(system, prompt, temperature=0.5)
    except Exception as exc:
        if _is_llm_unavailable(exc):
            raise RuntimeError(f"LLM_UNAVAILABLE: {exc}") from exc
        raise

    new_content = (new_text or "").strip()
    new_translation = await _generate_translation(new_content, draft.words)

    body_lower = new_content.lower()
    target_pool = draft.words or []
    covered = [w for w in target_pool if w and w.lower() in body_lower]

    return ArticleDraft(
        title="",
        content=new_content or draft.content,
        translation=new_translation or draft.translation,
        words=covered or draft.words,
        genre=draft.genre,
        theme=draft.theme,
        word_level=draft.word_level,
        tts_voice=draft.tts_voice,
        raw_response=new_text,
    )


__all__ = ["write", "rewrite"]
