"""Reward-task service for the 文章背词 backend.

Tracks the five new-user reward tasks (complete profile, add 30 words, use AI
lookup 10x, generate first article, bind phone) and grants membership days when
their underlying conditions are met.

Membership granting is delegated to ``services.membership`` via lazy imports so
this module can be imported standalone (and so a partially-initialised
membership module never causes circular failures).
"""

from __future__ import annotations

import logging
from typing import Optional

import aiosqlite

from database import get_db

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Task definitions
# ---------------------------------------------------------------------------

TASK_DEFS = [
    {
        "slug": "complete_profile",
        "title": "完善个人资料",
        "description": "填写学校、年级、学习水平、头像，并保存。",
        "days": 3,
    },
    {
        "slug": "add_30_words",
        "title": "导入 30 个单词",
        "description": "在词汇本累计添加 30 个单词。",
        "days": 1,
    },
    {
        "slug": "use_lookup_10x",
        "title": "使用 AI 查词 10 次",
        "description": "使用 AI 查词功能查询 10 个单词或短语。",
        "days": 1,
    },
    {
        "slug": "first_article",
        "title": "生成第一篇文章",
        "description": "使用词汇生成你的第一篇文章。",
        "days": 1,
    },
    {
        "slug": "bind_phone",
        "title": "绑定手机号",
        "description": "在个人资料中填写手机号。",
        "days": 1,
    },
    {
        "slug": "first_study_session",
        "title": "完成首次背单词",
        "description": "在「背单词」页面学完任意一组单词。",
        "days": 1,
    },
    {
        "slug": "study_streak_3",
        "title": "连续学习 3 天",
        "description": "连续 3 天每天打开「背单词」并完成至少一次学习。",
        "days": 2,
    },
    {
        "slug": "master_50_words",
        "title": "掌握 50 个单词",
        "description": "在「背单词」中累计掌握 50 个单词（间隔 ≥ 21 天）。",
        "days": 2,
    },
]

CAP_DAYS = 10

_TASKS_BY_SLUG = {t["slug"]: t for t in TASK_DEFS}


# ---------------------------------------------------------------------------
# Membership bridge (lazy)
# ---------------------------------------------------------------------------

async def _grant_days(user_id: int, days: int, slug: str) -> bool:
    """Call membership.grant_days; return False if membership module missing."""
    try:
        from services.membership import grant_days  # type: ignore
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("membership.grant_days unavailable, skipping grant: %s", exc)
        return False
    try:
        await grant_days(user_id, days, "task", slug)
        return True
    except Exception as exc:
        logger.error("membership.grant_days failed for user=%s slug=%s: %s", user_id, slug, exc)
        return False


async def _total_granted_days_via_tasks(user_id: int) -> int:
    """Call membership.total_granted_days_via_tasks; fallback to local count."""
    try:
        from services.membership import total_granted_days_via_tasks  # type: ignore
    except Exception as exc:
        logger.warning(
            "membership.total_granted_days_via_tasks unavailable, "
            "falling back to user_task_completions sum: %s",
            exc,
        )
        return await _local_total_granted_days(user_id)
    try:
        return int(await total_granted_days_via_tasks(user_id))
    except Exception as exc:
        logger.error(
            "membership.total_granted_days_via_tasks failed for user=%s: %s", user_id, exc
        )
        return await _local_total_granted_days(user_id)


async def _local_total_granted_days(user_id: int) -> int:
    async with get_db() as db:
        async with db.execute(
            "SELECT COALESCE(SUM(days_granted), 0) AS total "
            "FROM user_task_completions WHERE user_id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
            return int(row["total"]) if row and row["total"] is not None else 0


# ---------------------------------------------------------------------------
# Condition checks
# ---------------------------------------------------------------------------

async def _completed_slugs(user_id: int) -> set[str]:
    async with get_db() as db:
        async with db.execute(
            "SELECT task_slug FROM user_task_completions WHERE user_id = ?",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
    return {row["task_slug"] for row in rows}


async def check_task_condition(user_id: int, slug: str) -> bool:
    """Return whether the underlying condition for the task is currently met."""
    if slug not in _TASKS_BY_SLUG:
        raise ValueError(f"未知任务: {slug}")

    async with get_db() as db:
        if slug == "complete_profile":
            async with db.execute(
                "SELECT school, grade, learning_level, avatar FROM users WHERE id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            if not row:
                return False
            for key in ("school", "grade", "learning_level", "avatar"):
                value = row[key]
                if value is None or not str(value).strip():
                    return False
            return True

        if slug == "add_30_words":
            async with db.execute(
                "SELECT COUNT(*) AS c FROM user_words WHERE user_id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            return bool(row) and int(row["c"]) >= 30

        if slug == "use_lookup_10x":
            async with db.execute(
                "SELECT lookup_count FROM users WHERE id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            return bool(row) and int(row["lookup_count"] or 0) >= 10

        if slug == "first_article":
            async with db.execute(
                "SELECT COUNT(*) AS c FROM user_articles WHERE user_id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            return bool(row) and int(row["c"]) >= 1

        if slug == "bind_phone":
            async with db.execute(
                "SELECT phone FROM users WHERE id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            if not row:
                return False
            phone = row["phone"]
            return phone is not None and len(str(phone).strip()) > 0

        if slug == "first_study_session":
            async with db.execute(
                "SELECT COUNT(*) AS c FROM user_study_sessions WHERE user_id = ?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            return bool(row) and int(row["c"] or 0) >= 1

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
                dates = [r["session_date"] for r in await cur.fetchall()]
            if len(dates) < 3:
                return False
            from datetime import date as _date, timedelta as _td
            try:
                parsed = [_date.fromisoformat(d) for d in dates]
            except ValueError:
                return False
            # Look for any 3 consecutive days in the recent history.
            parsed_set = set(parsed)
            for d in parsed:
                if (d - _td(days=1)) in parsed_set and (d - _td(days=2)) in parsed_set:
                    return True
            return False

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
            return bool(row) and int(row["c"] or 0) >= 50

    # Unreachable: every known slug handled above.
    raise ValueError(f"未实现任务条件: {slug}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def list_user_tasks(user_id: int) -> dict:
    """Return task definitions plus per-user completion + cap status."""
    completed = await _completed_slugs(user_id)
    total_days = await _total_granted_days_via_tasks(user_id)
    tasks = [
        {
            "slug": t["slug"],
            "title": t["title"],
            "description": t["description"],
            "days": t["days"],
            "completed": t["slug"] in completed,
        }
        for t in TASK_DEFS
    ]
    return {
        "tasks": tasks,
        "total_granted_days": int(total_days),
        "cap_reached": int(total_days) >= CAP_DAYS,
    }


async def try_complete_task(user_id: int, slug: str) -> dict:
    """Try to mark a task complete and grant the associated membership days."""
    task = _TASKS_BY_SLUG.get(slug)
    if not task:
        raise ValueError(f"未知任务: {slug}")

    # 2. Already completed?
    async with get_db() as db:
        async with db.execute(
            "SELECT days_granted FROM user_task_completions "
            "WHERE user_id = ? AND task_slug = ?",
            (user_id, slug),
        ) as cur:
            existing = await cur.fetchone()
    if existing is not None:
        total_days = await _total_granted_days_via_tasks(user_id)
        return {
            "completed": True,
            "newly_completed": False,
            "days_granted": int(existing["days_granted"] or 0),
            "cap_reached": int(total_days) >= CAP_DAYS,
            "message": "任务已完成",
        }

    # 3. Condition met?
    if not await check_task_condition(user_id, slug):
        total_days = await _total_granted_days_via_tasks(user_id)
        return {
            "completed": False,
            "newly_completed": False,
            "days_granted": 0,
            "cap_reached": int(total_days) >= CAP_DAYS,
            "message": "尚未达成任务条件",
        }

    # 4. Cap check.
    current_total = await _total_granted_days_via_tasks(user_id)
    if current_total + task["days"] > CAP_DAYS:
        try:
            async with get_db() as db:
                await db.execute(
                    "INSERT INTO user_task_completions (user_id, task_slug, days_granted) "
                    "VALUES (?, ?, 0)",
                    (user_id, slug),
                )
                await db.commit()
        except aiosqlite.IntegrityError:
            # Concurrent insert won — treat as already completed.
            total_days = await _total_granted_days_via_tasks(user_id)
            return {
                "completed": True,
                "newly_completed": False,
                "days_granted": 0,
                "cap_reached": int(total_days) >= CAP_DAYS,
                "message": "任务已完成",
            }
        return {
            "completed": True,
            "newly_completed": True,
            "days_granted": 0,
            "cap_reached": True,
            "message": "任务已达上限，无奖励发放",
        }

    # 5. Insert completion + grant days.
    try:
        async with get_db() as db:
            await db.execute(
                "INSERT INTO user_task_completions (user_id, task_slug, days_granted) "
                "VALUES (?, ?, ?)",
                (user_id, slug, task["days"]),
            )
            await db.commit()
    except aiosqlite.IntegrityError:
        # Lost the race: another coroutine already inserted the row.
        total_days = await _total_granted_days_via_tasks(user_id)
        return {
            "completed": True,
            "newly_completed": False,
            "days_granted": 0,
            "cap_reached": int(total_days) >= CAP_DAYS,
            "message": "任务已完成",
        }

    granted = await _grant_days(user_id, task["days"], slug)
    if not granted:
        # Membership grant failed; the completion row still exists so we
        # surface the result as completed with 0 effective days.
        logger.warning(
            "Task %s recorded for user=%s but membership grant failed", slug, user_id
        )

    total_days = await _total_granted_days_via_tasks(user_id)
    return {
        "completed": True,
        "newly_completed": True,
        "days_granted": task["days"],
        "cap_reached": int(total_days) >= CAP_DAYS,
        "message": f"任务完成，奖励 {task['days']} 天会员",
    }


async def auto_check_and_grant(user_id: int) -> list[dict]:
    """Run try_complete_task for every not-yet-completed task whose condition holds.

    Returns the list of results that became newly_completed.
    """
    completed = await _completed_slugs(user_id)
    results: list[dict] = []
    for task in TASK_DEFS:
        slug = task["slug"]
        if slug in completed:
            continue
        try:
            if not await check_task_condition(user_id, slug):
                continue
        except Exception as exc:
            logger.error("check_task_condition failed for user=%s slug=%s: %s", user_id, slug, exc)
            continue
        try:
            result = await try_complete_task(user_id, slug)
        except Exception as exc:
            logger.error("try_complete_task failed for user=%s slug=%s: %s", user_id, slug, exc)
            continue
        if result.get("newly_completed"):
            result_with_slug = {"slug": slug, **result}
            results.append(result_with_slug)
    return results


__all__ = [
    "TASK_DEFS",
    "CAP_DAYS",
    "list_user_tasks",
    "check_task_condition",
    "try_complete_task",
    "auto_check_and_grant",
]
