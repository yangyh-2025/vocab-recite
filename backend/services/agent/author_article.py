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

import hashlib
import logging
from typing import Awaitable, Callable, Iterable, Optional

from database import get_db
from services.agent.types import ArticleDraft, LintIssue, ProfileSnapshot
from services.agent.utils import shanghai_now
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


# Per-level rotating (genre → themes) pools. The writer picks one (genre, theme)
# pair per (date, user_id) hash so a user sees variety across days without ever
# being stranded on a topic outside their level.
_GENRE_THEMES_BY_LEVEL: dict[str, list[tuple[str, list[str]]]] = {
    "小学": [
        ("记叙文", ["家庭日常", "校园生活", "我的宠物", "假期记事", "节日见闻", "美食时光", "周末活动"]),
        ("说明文", ["小动物", "天气与季节", "玩具世界", "学校运动"]),
    ],
    "初中": [
        ("记叙文", ["友情故事", "校园趣事", "成长片段", "旅行见闻", "运动会", "兴趣爱好", "假期生活"]),
        ("说明文", ["科技产品", "环保行动", "动物保护", "健康饮食", "城市风貌"]),
        ("应用文", ["一封书信", "学校通知", "日记一则", "邀请函"]),
    ],
    "高中": [
        ("议论文", ["科技与生活", "传统文化", "环保与可持续", "教育与成长", "理想与现实"]),
        ("记叙文", ["成长故事", "社会观察", "人物片段", "旅行见闻", "校园回忆"]),
        ("说明文", ["科普现象", "文化习俗", "城市与乡村", "媒介素养"]),
    ],
    "六级": [
        ("议论文", ["教育公平", "科技与人文", "城市化进程", "气候变化", "全球化与本土"]),
        ("记叙文", ["人物特写", "历史片段", "文化变迁", "陌生城市"]),
        ("说明文", ["科学发现", "经济现象", "心理学常识", "传播媒介"]),
    ],
    "考研": [
        ("议论文", ["人工智能与社会", "可持续发展", "代际差异", "媒介与认知", "教育改革", "科技伦理"]),
        ("说明文", ["前沿科技", "社会心理学", "经济模型", "公共政策"]),
        ("记叙文", ["人物剪影", "历史回望", "文化片段"]),
    ],
}
_DEFAULT_GENRE_THEMES = _GENRE_THEMES_BY_LEVEL["初中"]


def _resolve_level(prefer_level: str | None) -> tuple[str, str]:
    """Return (level_label, level_constraint_text)."""
    if not prefer_level:
        prefer_level = "B1"
    label = _LEVEL_MAP.get(prefer_level.upper(), prefer_level)
    constraint = LEVEL_CONSTRAINTS.get(
        label, f"词汇难度应匹配{label}水平。"
    )
    return label, constraint


def _pick_genre_theme(
    level: str,
    user_id: int,
    blacklist: Iterable[str] | None = None,
    recent: Iterable[str] | None = None,
) -> tuple[str, str]:
    """Deterministically pick (genre, theme) for today, varying per user.

    Uses (date, user_id) as the seed so a single user sees a different theme
    each day, while different users on the same day get distinct picks. Any
    theme already on the user's blacklist or in the recent-served list is
    skipped if a non-conflicting alternative exists in the same pool.
    """
    pool = _GENRE_THEMES_BY_LEVEL.get(level, _DEFAULT_GENRE_THEMES)
    if not pool:
        return _DEFAULT_GENRE, _DEFAULT_THEME

    today = shanghai_now().date()
    seed = f"{today.toordinal()}|{int(user_id)}".encode("utf-8")
    h = int(hashlib.md5(seed).hexdigest(), 16)
    genre, themes = pool[h % len(pool)]
    if not themes:
        return genre, _DEFAULT_THEME

    avoid = {(t or "").strip() for t in (blacklist or []) if t}
    avoid.update((t or "").strip() for t in (recent or []) if t)
    n = len(themes)
    start = (h // 7) % n
    for offset in range(n):
        candidate = themes[(start + offset) % n]
        if candidate not in avoid:
            return genre, candidate
    # Everything's blacklisted/recent — fall back to the rotation pick anyway
    # so we don't end up with the literal default theme for a fancy level.
    return genre, themes[start]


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


async def _known_words_pool(user_id: int, limit: int = 50) -> list[str]:
    """Return up to ``limit`` words the user already knows (status>=1).

    Surfaces familiar vocabulary the writer can lean on as filler — keeps the
    article comfortable to read so the new/lapsed target words stand out.
    """
    sql = (
        "SELECT word FROM user_study_cards "
        "WHERE user_id = ? AND status >= 1 "
        "ORDER BY repetitions DESC, last_reviewed_at DESC "
        "LIMIT ?"
    )
    out: list[str] = []
    try:
        async with get_db() as db:
            async with db.execute(sql, (user_id, int(limit))) as cur:
                async for row in cur:
                    w = (row["word"] or "").strip()
                    if w:
                        out.append(w)
    except Exception as exc:
        logger.warning("author_article: known_words_pool failed user=%s: %s", user_id, exc)
    return out


async def _top_lookups(user_id: int, limit: int = 5) -> list[str]:
    """Return up to ``limit`` most recently looked-up phrases for this user."""
    sql = (
        "SELECT phrase FROM lookup_history "
        "WHERE user_id = ? ORDER BY last_at DESC LIMIT ?"
    )
    out: list[str] = []
    try:
        async with get_db() as db:
            async with db.execute(sql, (user_id, int(limit))) as cur:
                async for row in cur:
                    p = (row["phrase"] or "").strip()
                    if p:
                        out.append(p)
    except Exception as exc:
        logger.warning("author_article: top_lookups failed user=%s: %s", user_id, exc)
    return out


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


_RATIONALE_MARKER = "---RATIONALE---"


def _split_rationale(article_text: str) -> tuple[str, Optional[str]]:
    """Strip an optional ``---RATIONALE---`` trailer from the article body.

    The writer prompt asks the LLM to append a short Chinese rationale after
    a literal marker line. We tolerate variants (whitespace, lower-case
    ``rationale``) and silently drop the trailer when present.
    """
    text = (article_text or "")
    if not text:
        return text, None
    needle = _RATIONALE_MARKER
    idx = text.find(needle)
    if idx < 0:
        idx = text.lower().find(needle.lower())
    if idx < 0:
        return text.strip(), None
    body = text[:idx].rstrip()
    tail = text[idx + len(needle):].strip()
    rationale = tail.split("\n\n", 1)[0].strip() or None
    if rationale and len(rationale) > 500:
        rationale = rationale[:500].rstrip()
    return body, rationale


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
    stream_cb: Optional[Callable[[str], Awaitable[None]]] = None,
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

    genre, theme = _pick_genre_theme(label, user_id, topic_blacklist, recent)
    known_pool = await _known_words_pool(user_id, limit=50)
    top_lookups = await _top_lookups(user_id, limit=5)
    lapses_5 = list((profile.lapses_top_words or [])[:5])
    personality = (profile.personality_summary or "").strip()

    safe_pool_text = ", ".join(known_pool) if known_pool else "(无熟词信号 — 自由发挥)"
    lookups_text = "、".join(top_lookups) if top_lookups else "无"
    lapses_text = ", ".join(lapses_5) if lapses_5 else "无"
    personality_text = personality or "未生成"

    system = f"""You are a skilled English writer who tailors short reading passages for a single learner.

CRITICAL RULES:
1. You MUST write the ENTIRE article body in English ONLY.
2. You are STRICTLY FORBIDDEN from using any Chinese characters or other non-English languages in the article body itself.
3. VOCABULARY CONSTRAINT (STRICT): {constraint}
4. You MUST NOT use any word that exceeds the specified level syllabus.
5. Avoid topics in the user's blacklist.
6. Do NOT output a title.
7. Do NOT use markdown formatting such as **bold**, *italic*, or # headings."""

    prompt = f"""Write a personalized English article that incorporates AT LEAST 80% of these target words: {word_list}

Learner profile:
- Personality summary (Chinese, may be missing): {personality_text}
- Recently mistaken words (lapses, prioritize natural reuse): {lapses_text}
- Recently looked-up phrases (echo at most one if it fits naturally): {lookups_text}
- Familiar vocabulary the learner already knows (you may freely lean on these as filler): {safe_pool_text}

Article requirements:
- Genre: {genre}
- Theme: {theme}
- Vocabulary level: {label}
- Word count: between {min_w} and {max_w} words.
- Topic blacklist (DO NOT WRITE ABOUT): {blacklist_text}
- 近期写过的主题(尽量避免重复): {recent_text}
- Sentence length should suit the {label} level (shorter for lower levels).
- The article must read like one unified piece, not a stitched list of sentences.

OUTPUT FORMAT (STRICT):
1. First, output the plain English article body. NO title, NO markdown, NO Chinese, NO explanations.
2. Then, on a new line, output the literal marker `{_RATIONALE_MARKER}`.
3. After the marker, output a SHORT Chinese rationale (40-80 字, 一两句话) explaining why this article fits this learner today (mention level, theme, and why the target words were chosen). Plain text only, no markdown.

Example shape:
<article body in English>

{_RATIONALE_MARKER}
今天为你挑选的是…，重点复习…，因此…。"""

    if stream_cb is not None:
        from services.llm import chat_completion_stream

        chunks: list[str] = []
        try:
            async for piece in chat_completion_stream(system, prompt, temperature=0.7):
                chunks.append(piece)
                try:
                    await stream_cb(piece)
                except Exception as cb_exc:
                    logger.warning("author_article: stream_cb failed: %s", cb_exc)
                    # Don't abort the LLM call just because the SSE broadcast hiccupped.
            article_text = "".join(chunks)
        except Exception as exc:
            if _is_llm_unavailable(exc):
                raise RuntimeError(f"LLM_UNAVAILABLE: {exc}") from exc
            raise
    else:
        try:
            article_text = await chat_completion(system, prompt, temperature=0.7)
        except Exception as exc:
            if _is_llm_unavailable(exc):
                raise RuntimeError(f"LLM_UNAVAILABLE: {exc}") from exc
            raise

    raw_text = article_text or ""
    body_text, rationale = _split_rationale(raw_text)
    content = body_text.strip()
    translation = await _generate_translation(content, words)

    # Estimate which target words actually appear (case-insensitive).
    body_lower = content.lower()
    covered = [w for w in words if w and w.lower() in body_lower]

    draft = ArticleDraft(
        title="",
        content=content,
        translation=translation,
        words=covered,
        genre=genre,
        theme=theme,
        word_level=label,
        tts_voice=_DEFAULT_VOICE,
        raw_response=raw_text,
        rationale=rationale,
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
        rationale=draft.rationale,
    )


__all__ = ["write", "rewrite"]
