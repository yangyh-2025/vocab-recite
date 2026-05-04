"""Admin routes for the daily agent pipeline.

Backs the dashboards described in ``docs/AGENT_V3_SPEC.md`` §6.2. All routes
require ``get_current_admin``.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from database import get_db
from deps import get_current_admin

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["admin-agent"])


try:
    from zoneinfo import ZoneInfo  # type: ignore
    _SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover
    _SHANGHAI_TZ = timezone(timedelta(hours=8))


def _today_iso() -> str:
    return datetime.now(_SHANGHAI_TZ).date().isoformat()


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class AgentJobCancelRequest(BaseModel):
    user_id: int = Field(..., ge=1)
    plan_date: str


class BudgetUpdateRequest(BaseModel):
    budget_date: Optional[str] = None
    llm_limit: Optional[int] = Field(default=None, ge=0)
    tts_limit: Optional[int] = Field(default=None, ge=0)


_DATE_RE = None


def _validate_iso_date(value: str) -> bool:
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _registry(request: Request):
    reg = getattr(request.app.state, "agent_jobs", None)
    if reg is None:
        raise HTTPException(status_code=503, detail="代理任务注册表未初始化")
    return reg


def _snapshot(reg, job) -> Optional[dict]:
    if job is None:
        return None
    snap_fn = getattr(reg, "snapshot", None)
    if callable(snap_fn):
        try:
            snap = snap_fn(job)
            if isinstance(snap, dict):
                return snap
        except Exception as exc:
            logger.debug("registry.snapshot failed: %s", exc)
    return {
        "job_id": getattr(job, "job_id", None),
        "user_id": getattr(job, "user_id", None),
        "plan_date": getattr(job, "plan_date", None),
        "priority": getattr(job, "priority", None),
        "status": getattr(job, "status", None),
        "flags": dict(getattr(job, "flags", {}) or {}),
        "error": getattr(job, "error", None),
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/agent-runs")
async def list_agent_runs(
    _: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    async with get_db() as db:
        async with db.execute(
            """
            SELECT r.id, r.user_id, r.plan_date, r.status, r.priority,
                   r.words_ready_at, r.article_ready_at, r.audio_ready_at,
                   r.complete_at, r.article_id, r.llm_model, r.llm_tokens,
                   r.tts_chars, r.degraded, r.degrade_reason, r.error,
                   r.created_at, r.generator_version,
                   u.username
            FROM agent_daily_runs r
            LEFT JOIN users u ON u.id = r.user_id
            ORDER BY r.created_at DESC
            LIMIT 200
            """
        ) as cur:
            rows = await cur.fetchall()
    runs = [dict(r) for r in rows]
    return {"runs": runs}


@router.get("/agent-budget")
async def get_agent_budget(
    _: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    today = _today_iso()
    async with get_db() as db:
        async with db.execute(
            """
            SELECT stat_date, llm_tokens, tts_chars, llm_limit, tts_limit,
                   run_count, fail_count, updated_at
            FROM agent_daily_budget
            WHERE stat_date = ?
            """,
            (today,),
        ) as cur:
            budget_row = await cur.fetchone()

        async with db.execute(
            """
            SELECT b.user_id, u.username, b.llm_tokens, b.tts_chars, b.run_count,
                   (b.llm_tokens + b.tts_chars * 0.001) AS spend_score
            FROM agent_user_budget b
            LEFT JOIN users u ON u.id = b.user_id
            WHERE b.stat_date = ?
            ORDER BY spend_score DESC
            LIMIT 20
            """,
            (today,),
        ) as cur:
            top_rows = await cur.fetchall()

    return {
        "stat_date": today,
        "platform": dict(budget_row) if budget_row else None,
        "top_spenders": [dict(r) for r in top_rows],
    }


@router.get("/agent-jobs/current")
async def get_agent_jobs_current(
    request: Request,
    _: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    reg = _registry(request)

    # Prefer a structured method if the registry exposes one.
    current_fn = getattr(reg, "current_state", None)
    if callable(current_fn):
        try:
            data = current_fn()
            if asyncio.iscoroutine(data):
                data = await data
            if isinstance(data, dict):
                return data
        except Exception as exc:
            logger.debug("registry.current_state failed: %s", exc)

    # Fall back to inspecting public-ish attributes.
    queues_attr = getattr(reg, "_queues", None) or getattr(reg, "queues", None)
    queue_lengths: dict[str, int] = {}
    if isinstance(queues_attr, dict):
        for name, q in queues_attr.items():
            try:
                queue_lengths[name] = q.qsize()
            except Exception:
                queue_lengths[name] = 0

    jobs_map = getattr(reg, "_jobs", None) or getattr(reg, "jobs", None)
    inflight_snaps: list[dict] = []
    if isinstance(jobs_map, dict):
        for job in jobs_map.values():
            try:
                snap = _snapshot(reg, job)
                if snap is not None:
                    inflight_snaps.append(snap)
            except Exception:
                continue

    return {
        "queue_lengths": queue_lengths,
        "in_flight": inflight_snaps,
    }


@router.get("/agent-jobs/stream")
async def stream_agent_jobs(
    request: Request,
    _: dict = Depends(get_current_admin),
) -> StreamingResponse:
    """Admin-global SSE: every user's job lifecycle events.

    If the registry exposes ``subscribe_global``, fan out from it. Otherwise
    fall back to polling ``/agent-jobs/current`` every 2s (acceptable for v1
    per spec §6.2 fallback note).
    """
    reg = _registry(request)
    subscribe_global = getattr(reg, "subscribe_global", None)
    unsubscribe_global = getattr(reg, "unsubscribe_global", None)

    if callable(subscribe_global):
        queue: asyncio.Queue = subscribe_global()

        async def push_generator():
            try:
                while True:
                    if await request.is_disconnected():
                        return
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
                        continue
                    except asyncio.CancelledError:
                        return
                    if not isinstance(event, dict):
                        continue
                    if event.get("type") == "shutdown":
                        # Registry is going away; tell the client and stop.
                        yield (
                            "event: shutdown\n"
                            f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                        )
                        return
                    event_type = event.get("type") or "message"
                    payload = json.dumps(event, ensure_ascii=False)
                    yield f"event: {event_type}\ndata: {payload}\n\n"
            finally:
                if callable(unsubscribe_global):
                    try:
                        unsubscribe_global(queue)
                    except Exception as exc:
                        logger.debug("unsubscribe_global failed: %s", exc)

        return StreamingResponse(push_generator(), media_type="text/event-stream")

    # Polling fallback.
    async def poll_generator():
        last_payload: Optional[str] = None
        while True:
            if await request.is_disconnected():
                return
            try:
                snapshot_payload = {
                    "type": "snapshot",
                    "data": await _collect_current_snapshot(reg),
                }
                serialized = json.dumps(snapshot_payload, ensure_ascii=False)
            except Exception as exc:
                logger.debug("admin stream snapshot failed: %s", exc)
                serialized = None

            if serialized and serialized != last_payload:
                yield f"data: {serialized}\n\n"
                last_payload = serialized
            else:
                yield ": ping\n\n"

            try:
                await asyncio.sleep(2.0)
            except asyncio.CancelledError:
                return

    return StreamingResponse(poll_generator(), media_type="text/event-stream")


async def _collect_current_snapshot(reg) -> dict:
    """Helper used by the polling fallback."""
    queues_attr = getattr(reg, "_queues", None) or getattr(reg, "queues", None)
    queue_lengths: dict[str, int] = {}
    if isinstance(queues_attr, dict):
        for name, q in queues_attr.items():
            try:
                queue_lengths[name] = q.qsize()
            except Exception:
                queue_lengths[name] = 0

    jobs_map = getattr(reg, "_jobs", None) or getattr(reg, "jobs", None)
    inflight_snaps: list[dict] = []
    if isinstance(jobs_map, dict):
        for job in jobs_map.values():
            snap = _snapshot(reg, job)
            if snap is not None:
                inflight_snaps.append(snap)
    return {
        "queue_lengths": queue_lengths,
        "in_flight": inflight_snaps,
    }


@router.post("/agent-jobs/cancel")
async def cancel_agent_job(
    body: AgentJobCancelRequest,
    request: Request,
    _: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    reg = _registry(request)
    user_id = int(body.user_id)
    plan_date = body.plan_date

    cancel_fn = getattr(reg, "cancel", None)
    if callable(cancel_fn):
        try:
            ok = cancel_fn(user_id=user_id, plan_date=plan_date)
            if asyncio.iscoroutine(ok):
                ok = await ok
            return {"cancelled": bool(ok)}
        except Exception as exc:
            logger.warning("registry.cancel failed user=%s date=%s: %s", user_id, plan_date, exc)

    # Fallback: locate the in-flight job and set its cancel_event.
    jobs_map = getattr(reg, "_jobs", None) or getattr(reg, "jobs", None)
    if isinstance(jobs_map, dict):
        for job in jobs_map.values():
            if (
                getattr(job, "user_id", None) == user_id
                and getattr(job, "plan_date", None) == plan_date
            ):
                ev = getattr(job, "cancel_event", None)
                if ev is not None and hasattr(ev, "set"):
                    ev.set()
                    return {"cancelled": True}
    raise HTTPException(status_code=404, detail="未找到匹配的代理任务")


@router.post("/agent-runs/{run_id}/replay")
async def replay_agent_run(
    run_id: int,
    request: Request,
    _: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    async with get_db() as db:
        async with db.execute(
            "SELECT id, user_id, plan_date FROM agent_daily_runs WHERE id = ?",
            (run_id,),
        ) as cur:
            row = await cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="运行记录不存在")
    user_id = int(row["user_id"])
    plan_date = str(row["plan_date"])

    if plan_date > _today_iso():
        raise HTTPException(status_code=400, detail="不允许回放未来日期的运行")

    reg = getattr(request.app.state, "agent_jobs", None)
    if reg is None:
        raise HTTPException(status_code=503, detail="Agent 调度器未启动")
    enqueue = getattr(reg, "enqueue", None)
    if not callable(enqueue):
        raise HTTPException(status_code=503, detail="队列未就绪")

    job = await enqueue(
        user_id=user_id,
        plan_date=plan_date,
        priority="instant",
        reason="admin_replay",
    )
    return {"job": _snapshot(reg, job)}


@router.put("/agent-budget")
async def update_agent_budget(
    body: BudgetUpdateRequest,
    _: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    if body.llm_limit is None and body.tts_limit is None:
        raise HTTPException(status_code=400, detail="必须提供 llm_limit 或 tts_limit")

    stat_date = body.budget_date or _today_iso()
    if not _validate_iso_date(stat_date):
        raise HTTPException(status_code=400, detail="budget_date 格式无效，应为 YYYY-MM-DD")

    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO agent_daily_budget
                (stat_date, llm_limit, tts_limit, llm_tokens, tts_chars,
                 run_count, fail_count)
            VALUES (?, COALESCE(?, 5000000), COALESCE(?, 2000000), 0, 0, 0, 0)
            ON CONFLICT(stat_date) DO UPDATE SET
                llm_limit = COALESCE(?, llm_limit),
                tts_limit = COALESCE(?, tts_limit),
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                stat_date,
                body.llm_limit,
                body.tts_limit,
                body.llm_limit,
                body.tts_limit,
            ),
        )
        await db.commit()
        async with db.execute(
            """
            SELECT stat_date, llm_tokens, tts_chars, llm_limit, tts_limit,
                   run_count, fail_count, updated_at
            FROM agent_daily_budget WHERE stat_date = ?
            """,
            (stat_date,),
        ) as cur:
            row = await cur.fetchone()
    return {"budget": dict(row) if row else None}
