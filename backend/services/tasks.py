"""3-tier task system for the 文中背单词 backend.

Tasks are split into three categories:
  - newbie  : period='once', completed once per user
  - daily   : period='YYYY-MM-DD' (Asia/Shanghai), reset every day
  - weekly  : period='YYYY-MM-DD/YYYY-MM-DD' rolling 7-day window anchored
              to the user's signup date (each user's "week" starts on the
              same weekday they signed up)

Progress is computed live from authoritative tables (users, user_words,
user_articles, user_study_sessions, user_study_cards, user_daily_stats).
Claim state is persisted in user_task_progress with a UNIQUE
(user_id, task_slug, period) constraint — so each period can only be
claimed once.

Daily and weekly tasks are sampled from a pool: each user gets a
deterministic random selection of 3 daily slugs and 3 weekly slugs per
period, persisted in ``task_pool_assignments``.

Rewards are paid in points via services.points.grant_points (source='task').
"""

from __future__ import annotations

import json
import logging
import random
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import aiosqlite

from database import get_db
from services import points

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Time helpers (Asia/Shanghai)
# ---------------------------------------------------------------------------

try:
    from zoneinfo import ZoneInfo  # type: ignore
    _SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover - fallback when tzdata unavailable
    _SHANGHAI_TZ = timezone(timedelta(hours=8))


def _shanghai_now() -> datetime:
    return datetime.now(_SHANGHAI_TZ)


def _today_shanghai() -> str:
    return _shanghai_now().date().isoformat()


# Cache user signup anchor to avoid hitting the DB for every weekly task.
_anchor_cache: dict[int, date] = {}


async def _user_anchor_date(user_id: int) -> date:
    """Return the user's signup date in Asia/Shanghai. Cached per-process."""
    cached = _anchor_cache.get(user_id)
    if cached is not None:
        return cached
    async with get_db() as db:
        async with db.execute(
            "SELECT created_at FROM users WHERE id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
    if not row or not row["created_at"]:
        # Fallback: use today (no historical anchor available).
        anchor = _shanghai_now().date()
    else:
        raw = str(row["created_at"]).strip()
        parsed: Optional[datetime] = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(raw[:19], fmt)
                break
            except ValueError:
                continue
        if parsed is None:
            try:
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                parsed = None
        if parsed is None:
            anchor = _shanghai_now().date()
        else:
            # users.created_at is stored as UTC (CURRENT_TIMESTAMP). Convert to
            # Asia/Shanghai before extracting the date.
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            anchor = parsed.astimezone(_SHANGHAI_TZ).date()
    _anchor_cache[user_id] = anchor
    return anchor


async def _rolling_week_period(user_id: int) -> str:
    """Personal 7-day window anchored to the user's signup date.

    Returns ``'YYYY-MM-DD/YYYY-MM-DD'`` (start/end inclusive, length 7 days).
    """
    anchor = await _user_anchor_date(user_id)
    today = _shanghai_now().date()
    delta_days = (today - anchor).days
    if delta_days < 0:
        # Future-dated anchor (shouldn't happen) — treat today as anchor.
        start = today
    else:
        n = delta_days // 7
        start = anchor + timedelta(days=7 * n)
    end = start + timedelta(days=6)
    return f"{start.isoformat()}/{end.isoformat()}"


async def _rolling_week_bounds(user_id: int) -> tuple[str, str]:
    """Return (start, end) ISO date strings for the user's current rolling week."""
    period = await _rolling_week_period(user_id)
    start, end = period.split("/", 1)
    return start, end


async def _period_for(category: str, user_id: int) -> str:
    if category == "newbie":
        return "once"
    if category == "daily":
        return _today_shanghai()
    if category == "weekly":
        return await _rolling_week_period(user_id)
    raise ValueError(f"未知任务类别: {category}")


# ---------------------------------------------------------------------------
# Task definitions
# ---------------------------------------------------------------------------

TASK_DEFS: list[dict] = [
    # ---- Newbie (period='once') ----
    {
        "slug": "complete_profile",
        "title": "完善个人资料",
        "description": "填写学校、年级、学习水平、头像，并保存。",
        "category": "newbie",
        "target": 1,
        "points": 1000,
    },
    {
        "slug": "add_30_words",
        "title": "导入 30 个单词",
        "description": "在词汇本累计添加 30 个单词。",
        "category": "newbie",
        "target": 30,
        "points": 500,
    },
    {
        "slug": "use_lookup_10x",
        "title": "使用 AI 查词 10 次",
        "description": "使用 AI 查词功能查询 10 个单词或短语。",
        "category": "newbie",
        "target": 10,
        "points": 500,
    },
    {
        "slug": "first_article",
        "title": "生成第一篇文章",
        "description": "使用词汇生成你的第一篇文章。",
        "category": "newbie",
        "target": 1,
        "points": 500,
    },
    {
        "slug": "first_study_session",
        "title": "完成首次背单词",
        "description": "在「背单词」页面学完任意一组单词。",
        "category": "newbie",
        "target": 1,
        "points": 500,
    },
    {
        "slug": "study_streak_3",
        "title": "连续学习 3 天",
        "description": "连续 3 天每天打开「背单词」并完成至少一次学习。",
        "category": "newbie",
        "target": 3,
        "points": 1000,
    },
    {
        "slug": "master_50_words",
        "title": "掌握 50 个单词",
        "description": "在「背单词」中累计掌握 50 个单词（间隔 ≥ 21 天）。",
        "category": "newbie",
        "target": 50,
        "points": 1000,
    },
    # ---- Daily (period='YYYY-MM-DD') ----
    {
        "slug": "daily_study",
        "title": "今日完成一次背单词",
        "description": "今天在「背单词」中完成一次学习。",
        "category": "daily",
        "target": 1,
        "points": 200,
    },
    {
        "slug": "daily_lookup",
        "title": "今日查词 3 次",
        "description": "今天使用 AI 查词功能 3 次。",
        "category": "daily",
        "target": 3,
        "points": 200,
    },
    {
        "slug": "daily_article",
        "title": "今日生成或阅读 1 篇文章",
        "description": "今天生成或阅读至少 1 篇文章。",
        "category": "daily",
        "target": 1,
        "points": 200,
    },
    # ---- Weekly (period='YYYY-Www') ----
    {
        "slug": "weekly_study_5d",
        "title": "本周学习 5 天",
        "description": "本周累计学习 5 天。",
        "category": "weekly",
        "target": 5,
        "points": 1000,
    },
    {
        "slug": "weekly_articles",
        "title": "本周生成 2 篇文章",
        "description": "本周累计生成 2 篇文章。",
        "category": "weekly",
        "target": 2,
        "points": 1000,
    },
    {
        "slug": "weekly_master",
        "title": "本周掌握 10 个单词",
        "description": "本周累计掌握 10 个单词。",
        "category": "weekly",
        "target": 10,
        "points": 1000,
    },
    # ---- Agent V3 — daily learning pack tasks ----
    {
        "slug": "agent_first_use",
        "title": "首次完成今日学习包",
        "description": "完成你的第一份AI每日学习包。",
        "category": "newbie",
        "target": 1,
        "points": 500,
    },
    {
        "slug": "daily_agent_words",
        "title": "今日完成所有AI推送词",
        "description": "今日学习包内全部单词翻面或标记。",
        "category": "daily",
        "target": 1,
        "points": 300,
    },
    {
        "slug": "daily_agent_article",
        "title": "今日读完AI文章",
        "description": "今日学习包配套文章读完。",
        "category": "daily",
        "target": 1,
        "points": 200,
    },
    {
        "slug": "daily_agent_perfect",
        "title": "今日全部满意",
        "description": "今日所有词标记『认识』+ 文章👍。",
        "category": "daily",
        "target": 1,
        "points": 500,
    },
    {
        "slug": "agent_streak_7",
        "title": "连续 7 天完成学习包",
        "description": "连续 7 天完成今日学习包。",
        "category": "weekly",
        "target": 7,
        "points": 1500,
    },
    {
        "slug": "agent_streak_30",
        "title": "连续 30 天完成学习包",
        "description": "连续 30 天完成今日学习包。",
        "category": "weekly",
        "target": 30,
        "points": 5000,
    },
    {
        "slug": "weekly_agent_streak_5",
        "title": "本周连续 5 天完成学习包",
        "description": "本周内连续 5 天完成今日学习包。",
        "category": "weekly",
        "target": 5,
        "points": 1000,
    },
    {
        "slug": "weekly_agent_master_20",
        "title": "本周掌握 20 个 Agent 推送词",
        "description": "本周通过 AI 学习包掌握 (rate=2) 20 个新词。",
        "category": "weekly",
        "target": 20,
        "points": 1500,
    },
]

_TASKS_BY_SLUG: dict[str, dict] = {t["slug"]: t for t in TASK_DEFS}


# ---------------------------------------------------------------------------
# Task pools — daily/weekly slugs are sampled per-user/per-period
# ---------------------------------------------------------------------------

DAILY_POOL: list[str] = [t["slug"] for t in TASK_DEFS if t["category"] == "daily"]
WEEKLY_POOL: list[str] = [t["slug"] for t in TASK_DEFS if t["category"] == "weekly"]


async def get_assigned_slugs(user_id: int, pool: str, period: str) -> list[str]:
    """Return the 3 deterministic-randomly-sampled slugs for this user/pool/period.

    The selection is persisted to ``task_pool_assignments`` on first request so
    it remains stable for the rest of the period even if the candidate pool is
    later modified.
    """
    if pool == "daily":
        candidates = DAILY_POOL
    elif pool == "weekly":
        candidates = WEEKLY_POOL
    else:
        raise ValueError(f"未知任务池: {pool}")

    async with get_db() as db:
        async with db.execute(
            "SELECT slugs FROM task_pool_assignments "
            "WHERE user_id = ? AND pool = ? AND period = ?",
            (user_id, pool, period),
        ) as cur:
            row = await cur.fetchone()
        if row and row["slugs"]:
            try:
                slugs = json.loads(row["slugs"])
                if isinstance(slugs, list) and slugs:
                    # Filter out any slugs that no longer exist in the pool.
                    valid = [s for s in slugs if s in candidates]
                    if valid:
                        return valid
            except (json.JSONDecodeError, TypeError):
                pass

        seed = hash((user_id, pool, period)) & 0x7FFFFFFF
        sample = random.Random(seed).sample(candidates, k=min(3, len(candidates)))
        try:
            await db.execute(
                "INSERT INTO task_pool_assignments (user_id, pool, period, slugs) "
                "VALUES (?, ?, ?, ?)",
                (user_id, pool, period, json.dumps(sample)),
            )
            await db.commit()
        except aiosqlite.IntegrityError:
            # Concurrent insert — re-read the winner.
            async with db.execute(
                "SELECT slugs FROM task_pool_assignments "
                "WHERE user_id = ? AND pool = ? AND period = ?",
                (user_id, pool, period),
            ) as cur:
                row2 = await cur.fetchone()
            if row2 and row2["slugs"]:
                try:
                    slugs2 = json.loads(row2["slugs"])
                    if isinstance(slugs2, list) and slugs2:
                        return [s for s in slugs2 if s in candidates] or sample
                except (json.JSONDecodeError, TypeError):
                    pass
        return sample


# ---------------------------------------------------------------------------
# Progress computation
# ---------------------------------------------------------------------------

async def get_task_progress(user_id: int, slug: str) -> int:
    """Return current raw progress for a task, computed from source tables."""
    task = _TASKS_BY_SLUG.get(slug)
    if not task:
        raise ValueError(f"未知任务: {slug}")

    async with get_db() as db:
        if slug == "complete_profile":
            async with db.execute(
                "SELECT school, grade, learning_level, avatar FROM users WHERE id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            if not row:
                return 0
            for key in ("school", "grade", "learning_level", "avatar"):
                value = row[key]
                if value is None or not str(value).strip():
                    return 0
            return 1

        if slug == "add_30_words":
            async with db.execute(
                "SELECT COUNT(*) AS c FROM user_words WHERE user_id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            return int(row["c"]) if row else 0

        if slug == "use_lookup_10x":
            async with db.execute(
                "SELECT lookup_count FROM users WHERE id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            return int(row["lookup_count"] or 0) if row else 0

        if slug == "first_article":
            async with db.execute(
                "SELECT COUNT(*) AS c FROM user_articles WHERE user_id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            return int(row["c"]) if row else 0

        if slug == "first_study_session":
            async with db.execute(
                "SELECT COUNT(*) AS c FROM user_study_sessions WHERE user_id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            return int(row["c"] or 0) if row else 0

        if slug == "study_streak_3":
            async with db.execute(
                """
                SELECT session_date FROM user_study_sessions
                WHERE user_id = ?
                ORDER BY session_date DESC
                LIMIT 30
                """,
                (user_id,),
            ) as cur:
                rows = await cur.fetchall()
            dates: list[str] = [r["session_date"] for r in rows]
            if not dates:
                return 0
            from datetime import date as _date
            try:
                parsed = sorted({_date.fromisoformat(d) for d in dates}, reverse=True)
            except ValueError:
                return 0
            today = _shanghai_now().date()
            # Longest run of consecutive days ending at today (or yesterday if
            # today's session not yet recorded — but we only count if the run
            # touches today). Spec says "ending at today".
            if parsed[0] != today:
                return 0
            run = 1
            for i in range(1, len(parsed)):
                if parsed[i] == parsed[i - 1] - timedelta(days=1):
                    run += 1
                else:
                    break
            return min(run, 3)

        if slug == "master_50_words":
            async with db.execute(
                """
                SELECT COUNT(DISTINCT word) AS c
                FROM user_study_cards
                WHERE user_id = ? AND status = 3
                """,
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            return int(row["c"] or 0) if row else 0

        if slug == "daily_study":
            today = _today_shanghai()
            async with db.execute(
                "SELECT study_completed FROM user_daily_stats WHERE user_id = ? AND stat_date = ?",
                (user_id, today),
            ) as cur:
                row = await cur.fetchone()
            return int(row["study_completed"] or 0) if row else 0

        if slug == "daily_lookup":
            today = _today_shanghai()
            async with db.execute(
                "SELECT lookup_count FROM user_daily_stats WHERE user_id = ? AND stat_date = ?",
                (user_id, today),
            ) as cur:
                row = await cur.fetchone()
            return int(row["lookup_count"] or 0) if row else 0

        if slug == "daily_article":
            today = _today_shanghai()
            async with db.execute(
                "SELECT article_generated, article_read FROM user_daily_stats "
                "WHERE user_id = ? AND stat_date = ?",
                (user_id, today),
            ) as cur:
                row = await cur.fetchone()
            if not row:
                return 0
            return int(row["article_generated"] or 0) + int(row["article_read"] or 0)

        if slug == "weekly_study_5d":
            monday, sunday = await _rolling_week_bounds(user_id)
            async with db.execute(
                """
                SELECT COUNT(DISTINCT session_date) AS c
                FROM user_study_sessions
                WHERE user_id = ? AND session_date >= ? AND session_date <= ?
                """,
                (user_id, monday, sunday),
            ) as cur:
                row = await cur.fetchone()
            return int(row["c"] or 0) if row else 0

        if slug == "weekly_articles":
            monday, sunday = await _rolling_week_bounds(user_id)
            async with db.execute(
                """
                SELECT COALESCE(SUM(article_generated), 0) AS total
                FROM user_daily_stats
                WHERE user_id = ? AND stat_date BETWEEN ? AND ?
                """,
                (user_id, monday, sunday),
            ) as cur:
                row = await cur.fetchone()
            return int(row["total"] or 0) if row else 0

        if slug == "weekly_master":
            monday, sunday = await _rolling_week_bounds(user_id)
            async with db.execute(
                """
                SELECT COALESCE(SUM(master_count), 0) AS total
                FROM user_daily_stats
                WHERE user_id = ? AND stat_date BETWEEN ? AND ?
                """,
                (user_id, monday, sunday),
            ) as cur:
                row = await cur.fetchone()
            return int(row["total"] or 0) if row else 0

        # ---- Agent V3 ----

        if slug == "agent_first_use":
            async with db.execute(
                """
                SELECT 1 FROM agent_daily_runs
                WHERE user_id = ? AND status = 'complete'
                LIMIT 1
                """,
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            return 1 if row else 0

        if slug == "daily_agent_words":
            today = _today_shanghai()
            async with db.execute(
                """
                SELECT 1 FROM agent_daily_runs
                WHERE user_id = ? AND plan_date = ? AND status = 'complete'
                LIMIT 1
                """,
                (user_id, today),
            ) as cur:
                run_row = await cur.fetchone()
            if not run_row:
                return 0
            async with db.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN completed_at IS NOT NULL THEN 1 ELSE 0 END) AS done
                FROM agent_daily_words
                WHERE user_id = ? AND plan_date = ?
                """,
                (user_id, today),
            ) as cur:
                count_row = await cur.fetchone()
            if not count_row:
                return 0
            total = int(count_row["total"] or 0)
            done = int(count_row["done"] or 0)
            if total == 0:
                return 0
            return 1 if done >= total else 0

        if slug == "daily_agent_article":
            today = _today_shanghai()
            async with db.execute(
                """
                SELECT 1 FROM agent_daily_runs
                WHERE user_id = ? AND plan_date = ? AND status = 'complete'
                LIMIT 1
                """,
                (user_id, today),
            ) as cur:
                run_row = await cur.fetchone()
            if not run_row:
                return 0
            async with db.execute(
                """
                SELECT agent_article_read FROM user_daily_stats
                WHERE user_id = ? AND stat_date = ?
                """,
                (user_id, today),
            ) as cur:
                stat_row = await cur.fetchone()
            read = int((stat_row and stat_row["agent_article_read"]) or 0)
            return 1 if read >= 1 else 0

        if slug == "daily_agent_perfect":
            today = _today_shanghai()
            # 1) Run complete.
            async with db.execute(
                """
                SELECT 1 FROM agent_daily_runs
                WHERE user_id = ? AND plan_date = ? AND status = 'complete'
                LIMIT 1
                """,
                (user_id, today),
            ) as cur:
                run_row = await cur.fetchone()
            if not run_row:
                return 0
            # 2) Article read.
            async with db.execute(
                """
                SELECT agent_article_read FROM user_daily_stats
                WHERE user_id = ? AND stat_date = ?
                """,
                (user_id, today),
            ) as cur:
                stat_row = await cur.fetchone()
            if not stat_row or int(stat_row["agent_article_read"] or 0) < 1:
                return 0
            # 3) Article thumb_up.
            async with db.execute(
                """
                SELECT thumb_up FROM daily_agent_articles
                WHERE user_id = ? AND plan_date = ?
                """,
                (user_id, today),
            ) as cur:
                article_row = await cur.fetchone()
            if not article_row or int(article_row["thumb_up"] or 0) != 1:
                return 0
            # 4) All today's review words rated 2 (rate_2). The agent_daily_words
            # rows have source='review' for review picks. We require every one
            # of them to have a corresponding rate_2 event today.
            async with db.execute(
                """
                SELECT word FROM agent_daily_words
                WHERE user_id = ? AND plan_date = ? AND source = 'review'
                """,
                (user_id, today),
            ) as cur:
                review_rows = await cur.fetchall()
            review_words = [r["word"] for r in review_rows if r and r["word"]]
            if not review_words:
                # No review words today — perfection still requires the
                # other gates only.
                return 1
            placeholders = ",".join("?" for _ in review_words)
            async with db.execute(
                f"""
                SELECT DISTINCT word FROM user_study_events
                WHERE user_id = ? AND plan_date = ? AND event_type = 'rate_2'
                  AND word IN ({placeholders})
                """,
                (user_id, today, *review_words),
            ) as cur:
                rated_rows = await cur.fetchall()
            rated_words = {r["word"] for r in rated_rows if r and r["word"]}
            return 1 if all(w in rated_words for w in review_words) else 0

        if slug in {"agent_streak_7", "agent_streak_30"}:
            cap = 7 if slug == "agent_streak_7" else 30
            async with db.execute(
                """
                SELECT DISTINCT plan_date FROM agent_daily_runs
                WHERE user_id = ? AND status = 'complete'
                ORDER BY plan_date DESC
                LIMIT ?
                """,
                (user_id, cap + 5),
            ) as cur:
                rows = await cur.fetchall()
            dates = [r["plan_date"] for r in rows if r and r["plan_date"]]
            if not dates:
                return 0
            from datetime import date as _date
            try:
                parsed = sorted(
                    {_date.fromisoformat(d) for d in dates},
                    reverse=True,
                )
            except ValueError:
                return 0
            today = _shanghai_now().date()
            if parsed[0] != today:
                return 0
            run = 1
            for i in range(1, len(parsed)):
                if parsed[i] == parsed[i - 1] - timedelta(days=1):
                    run += 1
                else:
                    break
            return min(run, cap)

        if slug == "weekly_agent_streak_5":
            monday, sunday = await _rolling_week_bounds(user_id)
            async with db.execute(
                """
                SELECT DISTINCT plan_date FROM agent_daily_runs
                WHERE user_id = ? AND status = 'complete'
                  AND plan_date >= ? AND plan_date <= ?
                ORDER BY plan_date ASC
                """,
                (user_id, monday, sunday),
            ) as cur:
                rows = await cur.fetchall()
            dates = [r["plan_date"] for r in rows if r and r["plan_date"]]
            if not dates:
                return 0
            from datetime import date as _date
            try:
                parsed_days = sorted({_date.fromisoformat(d) for d in dates})
            except ValueError:
                return 0
            longest = 1
            current = 1
            for i in range(1, len(parsed_days)):
                if parsed_days[i] == parsed_days[i - 1] + timedelta(days=1):
                    current += 1
                    if current > longest:
                        longest = current
                else:
                    current = 1
            return min(longest, 5)

        if slug == "weekly_agent_master_20":
            monday, sunday = await _rolling_week_bounds(user_id)
            async with db.execute(
                """
                SELECT COUNT(DISTINCT use.word) AS c
                FROM user_study_events use
                JOIN agent_daily_words adw
                  ON adw.user_id = use.user_id
                 AND adw.plan_date = use.plan_date
                 AND adw.word = use.word
                WHERE use.user_id = ?
                  AND use.event_type = 'rate_2'
                  AND use.word IS NOT NULL
                  AND use.plan_date >= ? AND use.plan_date <= ?
                """,
                (user_id, monday, sunday),
            ) as cur:
                row = await cur.fetchone()
            count = int(row["c"] or 0) if row else 0
            return min(count, 20)

    raise ValueError(f"未实现任务进度计算: {slug}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def list_user_tasks(user_id: int) -> dict:
    """Return per-user task definitions split by tier with progress + claim flag."""
    daily_period = _today_shanghai()
    weekly_period = await _rolling_week_period(user_id)
    points_balance = await points.get_balance(user_id)

    out: dict = {
        "newbie_tasks": [],
        "daily_tasks": [],
        "weekly_tasks": [],
        "daily_period": daily_period,
        "weekly_period": weekly_period,
        "points_balance": points_balance,
    }

    bucket_map = {
        "newbie": "newbie_tasks",
        "daily": "daily_tasks",
        "weekly": "weekly_tasks",
    }

    daily_assigned = set(await get_assigned_slugs(user_id, "daily", daily_period))
    weekly_assigned = set(await get_assigned_slugs(user_id, "weekly", weekly_period))

    for t in TASK_DEFS:
        category = t["category"]
        # Filter daily/weekly to the user's assigned pool. Newbies stay full.
        if category == "daily" and t["slug"] not in daily_assigned:
            continue
        if category == "weekly" and t["slug"] not in weekly_assigned:
            continue

        period = await _period_for(category, user_id)
        try:
            progress = await get_task_progress(user_id, t["slug"])
        except Exception as exc:
            logger.error("get_task_progress failed user=%s slug=%s: %s", user_id, t["slug"], exc)
            progress = 0

        async with get_db() as db:
            async with db.execute(
                "SELECT claimed FROM user_task_progress "
                "WHERE user_id=? AND task_slug=? AND period=?",
                (user_id, t["slug"], period),
            ) as cur:
                row = await cur.fetchone()
        claimed = bool(row and int(row["claimed"] or 0))

        item = {
            "slug": t["slug"],
            "title": t["title"],
            "description": t["description"],
            "category": category,
            "target": t["target"],
            "points": t["points"],
            "progress": min(progress, t["target"]),
            "claimed": claimed,
            "period": period,
        }
        out[bucket_map[category]].append(item)

    return out


async def claim_task(user_id: int, slug: str) -> dict:
    """Claim the points reward for a completed task in the current period."""
    task = _TASKS_BY_SLUG.get(slug)
    if not task:
        raise ValueError(f"未知任务: {slug}")
    period = await _period_for(task["category"], user_id)

    # Daily/weekly slugs must be in the user's assigned pool for the period.
    if task["category"] in ("daily", "weekly"):
        assigned = await get_assigned_slugs(user_id, task["category"], period)
        if slug not in assigned:
            return {
                "claimed": False,
                "newly_claimed": False,
                "points_granted": 0,
                "points_balance": await points.get_balance(user_id),
                "message": "任务未分配",
            }

    progress = await get_task_progress(user_id, slug)

    # Already claimed for this period?
    async with get_db() as db:
        async with db.execute(
            "SELECT claimed, points_granted FROM user_task_progress "
            "WHERE user_id=? AND task_slug=? AND period=?",
            (user_id, slug, period),
        ) as cur:
            row = await cur.fetchone()
    if row and int(row["claimed"] or 0) == 1:
        return {
            "claimed": True,
            "newly_claimed": False,
            "points_granted": int(row["points_granted"] or 0),
            "points_balance": await points.get_balance(user_id),
            "message": "已领取",
        }

    if progress < task["target"]:
        return {
            "claimed": False,
            "newly_claimed": False,
            "points_granted": 0,
            "points_balance": await points.get_balance(user_id),
            "message": "尚未达成任务条件",
        }

    # Insert / upsert. UNIQUE(user_id, task_slug, period) protects races.
    try:
        async with get_db() as db:
            await db.execute(
                """
                INSERT INTO user_task_progress
                  (user_id, task_slug, period, progress, target, claimed, points_granted, completed_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
                """,
                (user_id, slug, period, progress, task["target"], task["points"]),
            )
            await db.commit()
    except aiosqlite.IntegrityError:
        # Concurrent insert won — re-read and surface its result.
        async with get_db() as db:
            async with db.execute(
                "SELECT claimed, points_granted FROM user_task_progress "
                "WHERE user_id=? AND task_slug=? AND period=?",
                (user_id, slug, period),
            ) as cur:
                row2 = await cur.fetchone()
        return {
            "claimed": True,
            "newly_claimed": False,
            "points_granted": int((row2 and row2["points_granted"]) or 0),
            "points_balance": await points.get_balance(user_id),
            "message": "已领取",
        }

    new_balance = await points.grant_points(
        user_id, task["points"], "task", ref_id=f"{slug}:{period}"
    )
    return {
        "claimed": True,
        "newly_claimed": True,
        "points_granted": task["points"],
        "points_balance": new_balance,
        "message": f"领取成功，获得 {task['points']} 积分",
    }


async def auto_check_and_claim(user_id: int) -> list[dict]:
    """Try to claim every completed-but-unclaimed task in the current period."""
    granted: list[dict] = []
    daily_period = _today_shanghai()
    weekly_period = await _rolling_week_period(user_id)
    daily_assigned = set(await get_assigned_slugs(user_id, "daily", daily_period))
    weekly_assigned = set(await get_assigned_slugs(user_id, "weekly", weekly_period))

    for t in TASK_DEFS:
        category = t["category"]
        if category == "daily" and t["slug"] not in daily_assigned:
            continue
        if category == "weekly" and t["slug"] not in weekly_assigned:
            continue
        try:
            res = await claim_task(user_id, t["slug"])
        except Exception as exc:
            logger.error("claim_task failed user=%s slug=%s: %s", user_id, t["slug"], exc)
            continue
        if res.get("newly_claimed"):
            granted.append({"slug": t["slug"], **res})
    return granted


__all__ = [
    "TASK_DEFS",
    "DAILY_POOL",
    "WEEKLY_POOL",
    "get_assigned_slugs",
    "list_user_tasks",
    "get_task_progress",
    "claim_task",
    "auto_check_and_claim",
]
