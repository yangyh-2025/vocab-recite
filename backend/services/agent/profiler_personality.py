"""PersonalityProfiler sub-agent.

Once-a-week LLM-summarized profile of the user's recent learning behavior.

The summary is cached in ``users.agent_personality_summary`` with a
sibling timestamp ``users.agent_personality_summary_at``. Both columns are
created lazily on first call via :func:`database._ensure_column` — this is
the spec §5 footnote where worker-3 owns the column addition.

If the LLM is not configured (or fails), this returns ``None`` rather than
crashing — the orchestrator may pass the previous cached summary or none.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from database import _ensure_column, get_db
from services.agent.types import ProfileSnapshot

logger = logging.getLogger(__name__)

_CACHE_TTL_DAYS = 7


async def _ensure_personality_columns() -> None:
    """Idempotently add personality summary cache columns to ``users``."""
    async with get_db() as db:
        await _ensure_column(db, "users", "agent_personality_summary", "TEXT")
        await _ensure_column(db, "users", "agent_personality_summary_at", "TIMESTAMP")
        await db.commit()


def _stale(ts_str: Optional[str]) -> bool:
    if not ts_str:
        return True
    candidates = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
    )
    parsed: Optional[datetime] = None
    for fmt in candidates:
        try:
            parsed = datetime.strptime(ts_str[: len(fmt) + 6 if "%f" in fmt else len(fmt)], fmt)
            break
        except (ValueError, TypeError):
            continue
    if parsed is None:
        try:
            parsed = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        except (ValueError, TypeError):
            return True
    age = datetime.utcnow() - parsed
    return age > timedelta(days=_CACHE_TTL_DAYS)


def _build_prompt(profile: ProfileSnapshot, top_lookups: Optional[list[str]] = None) -> tuple[str, str]:
    rh = profile.rating_hist or {}
    r0 = int(rh.get(0, 0))
    r1 = int(rh.get(1, 0))
    r2 = int(rh.get(2, 0))
    skip_pct = round((profile.recent_skip_rate or 0.0) * 100, 1)
    delete_pct = round((profile.recent_delete_rate or 0.0) * 100, 1)
    top_lapses = ", ".join(profile.lapses_top_words[:10]) if profile.lapses_top_words else "(none)"
    lookups_str = ", ".join(top_lookups) if top_lookups else "无"

    system = (
        "You are an empathetic learning coach. Given a learner's recent "
        "study behavior signals, write a SHORT Chinese summary (50-80 字) "
        "describing their learning style, recurring weak spots, and one "
        "concrete suggestion. No greetings, no markdown, just the summary."
    )
    user_prompt = (
        f"近 14 天数据：\n"
        f"- 评分分布：不会={r0}, 模糊={r1}, 认识={r2}\n"
        f"- 跳过率={skip_pct}%，删除率={delete_pct}%\n"
        f"- 反复出错的词（lapses 高）：{top_lapses}\n"
        f"- 偏好水平：{profile.prefer_level or '未设置'}\n"
        f"- 不希望话题：{', '.join(profile.topic_blacklist) if profile.topic_blacklist else '无'}\n"
        f"- 最近查过的词/短语：{lookups_str}\n"
    )

    days_lapsed = int(getattr(profile, "days_since_last_complete", 999) or 999)
    if days_lapsed >= 3 and days_lapsed < 999:
        user_prompt += (
            f"- 用户已 {days_lapsed} 天未学习，请适当降低难度，多放熟词、短句、亲切语气。\n"
        )

    user_prompt += "请输出 50-80 字中文画像 + 一条具体建议。"
    return system, user_prompt


async def _top_lookups(user_id: int, limit: int = 5) -> list[str]:
    """Return up to ``limit`` most recently looked-up phrases for the user.

    Reads ``lookup_history`` ordered by ``last_at DESC``. Returns ``[]`` on any
    error so the caller can keep going without an LLM signal.
    """
    try:
        async with get_db() as db:
            async with db.execute(
                "SELECT phrase FROM lookup_history WHERE user_id = ? "
                "ORDER BY last_at DESC LIMIT ?",
                (user_id, limit),
            ) as cur:
                rows = await cur.fetchall()
    except Exception as exc:
        logger.warning(
            "profiler_personality: top_lookups query failed user=%s: %s",
            user_id,
            exc,
        )
        return []
    out: list[str] = []
    for r in rows:
        if isinstance(r, dict):
            phrase = r.get("phrase")
        else:
            try:
                phrase = r["phrase"]
            except (KeyError, IndexError, TypeError):
                phrase = r[0] if r else None
        if phrase:
            out.append(str(phrase))
    return out


async def maybe_run(user_id: int, profile: ProfileSnapshot) -> Optional[str]:
    """Return the personality summary, generating + caching if stale."""
    await _ensure_personality_columns()

    async with get_db() as db:
        async with db.execute(
            "SELECT agent_personality_summary, agent_personality_summary_at "
            "FROM users WHERE id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()

    if row is None:
        return None

    cached = row["agent_personality_summary"]
    cached_at = row["agent_personality_summary_at"]

    if cached and not _stale(cached_at):
        return cached

    # Stale or missing — try to regenerate via LLM.
    try:
        from services.llm import chat_completion

        top_lookups = await _top_lookups(user_id)
        system, user_prompt = _build_prompt(profile, top_lookups)
        summary = await chat_completion(system, user_prompt, temperature=0.4)
        summary = (summary or "").strip()
        if not summary:
            return cached or None

        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        async with get_db() as db:
            await db.execute(
                "UPDATE users SET agent_personality_summary = ?, "
                "agent_personality_summary_at = ? WHERE id = ?",
                (summary, now, user_id),
            )
            await db.commit()
        return summary
    except Exception as exc:
        logger.warning(
            "profiler_personality: LLM summary failed for user=%s: %s",
            user_id,
            exc,
        )
        return cached or None


__all__ = ["maybe_run", "_top_lookups"]
