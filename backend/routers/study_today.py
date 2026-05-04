"""User-facing routes for the daily agent learning pack.

Backs the "今日学习包" feature described in ``docs/AGENT_V3_SPEC.md`` §6.1.
All routes require ``get_current_user``; ``/regenerate`` additionally requires
PRO membership via ``require_member``.

The route handlers are intentionally thin — the heavy lifting lives in the
``services.agent`` package (registry + orchestrator + sub-agents). This file
mostly translates HTTP requests into registry calls and DB lookups.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from database import AUDIO_DIR, get_db
from deps import get_current_user
from services import daily_stats

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/study", tags=["study-today"])


# ---------------------------------------------------------------------------
# Time helper (Asia/Shanghai)
# ---------------------------------------------------------------------------

try:
    from zoneinfo import ZoneInfo  # type: ignore
    _SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover
    _SHANGHAI_TZ = timezone(timedelta(hours=8))


def _today_iso() -> str:
    return datetime.now(_SHANGHAI_TZ).date().isoformat()


def _now_shanghai() -> datetime:
    return datetime.now(_SHANGHAI_TZ)


# ---------------------------------------------------------------------------
# Allowed event types for /api/study/event
# ---------------------------------------------------------------------------

_ALLOWED_EVENT_TYPES = {
    "flip", "skip", "delete", "lookup",
    "rate_0", "rate_1", "rate_2",
    "article_open", "article_finish",
    "article_thumb_up", "article_thumb_down",
}


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class FeedbackRequest(BaseModel):
    thumb_up: int = Field(..., ge=0, le=1)
    text: Optional[str] = None


class EventRequest(BaseModel):
    word: Optional[str] = None
    event_type: str
    response_ms: Optional[int] = None
    payload: Optional[dict] = None


class TopicMuteRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=64)
    days: int = Field(default=7, ge=1, le=30)


class TopicUnmuteRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=64)


class PauseRequest(BaseModel):
    days: int = Field(ge=1, le=30)


# ---------------------------------------------------------------------------
# Registry helpers
# ---------------------------------------------------------------------------

def _registry(request: Request):
    """Return the AgentJobRegistry, or raise 503 if not yet wired up."""
    reg = getattr(request.app.state, "agent_jobs", None)
    if reg is None:
        raise HTTPException(status_code=503, detail="今日学习包服务尚未就绪")
    return reg


def _job_snapshot(reg, job) -> dict:
    """Best-effort snapshot. Falls back to a minimal dict if registry omits it."""
    if job is None:
        return None
    snap_fn = getattr(reg, "snapshot", None)
    try:
        if callable(snap_fn):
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
# DB helpers
# ---------------------------------------------------------------------------

async def _load_run_row(user_id: int, plan_date: str) -> Optional[dict]:
    async with get_db() as db:
        async with db.execute(
            """
            SELECT id, user_id, plan_date, status, priority,
                   words_ready_at, article_ready_at, audio_ready_at,
                   complete_at, article_id, llm_model, llm_tokens, tts_chars,
                   degraded, degrade_reason, error, created_at
            FROM agent_daily_runs
            WHERE user_id = ? AND plan_date = ?
            """,
            (user_id, plan_date),
        ) as cur:
            row = await cur.fetchone()
    return dict(row) if row else None


async def _today_prepare_count(user_id: int, plan_date: str) -> int:
    """Number of times this user has triggered prepare/regenerate today.

    First "prepare" is the natural signup hook; allow up to 3 manual/regen
    calls. Sums today's ``daily_agent_articles.regenerated_count`` plus
    ``agent_daily_runs`` count beyond the first row.
    """
    async with get_db() as db:
        async with db.execute(
            "SELECT COALESCE(MAX(regenerated_count), 0) FROM daily_agent_articles "
            "WHERE user_id = ? AND plan_date = ?",
            (user_id, plan_date),
        ) as cur:
            row = await cur.fetchone()
            regen = int(row[0]) if row and row[0] else 0
        async with db.execute(
            "SELECT COUNT(*) FROM agent_daily_runs WHERE user_id = ? AND plan_date = ?",
            (user_id, plan_date),
        ) as cur:
            row = await cur.fetchone()
            runs = int(row[0]) if row else 0
    return regen + max(runs - 1, 0)


async def _load_user_pause_until(user_id: int) -> Optional[str]:
    """Return ``users.agent_pause_until`` for the given user (or None)."""
    async with get_db() as db:
        async with db.execute(
            "SELECT agent_pause_until FROM users WHERE id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
    if not row:
        return None
    val = row[0] if not isinstance(row, dict) else row.get("agent_pause_until")
    return str(val) if val else None


def _is_pause_active(pause_until: Optional[str]) -> bool:
    """True if ``pause_until`` is a future ISO datetime."""
    if not pause_until:
        return False
    try:
        ts = datetime.fromisoformat(str(pause_until).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts > datetime.now(timezone.utc)


async def _enforce_prepare_quota(user_id: int, plan_date: str) -> None:
    """Raise 423 if paused, 429 if daily prepare cap reached."""
    pause_until = await _load_user_pause_until(user_id)
    if _is_pause_active(pause_until):
        raise HTTPException(
            status_code=423,
            detail=f"已暂停学习包推送, 直到 {pause_until}",
        )
    count = await _today_prepare_count(user_id, plan_date)
    if count >= 3:
        raise HTTPException(
            status_code=429,
            detail="今日 prepare 次数已达上限 (3/天)",
        )


def _row_to_state(row: Optional[dict], snap: Optional[dict]) -> dict:
    """Compose the /state response from DB row + in-memory snapshot."""
    flags = (snap or {}).get("flags") or {}
    if row is None and not snap:
        return {
            "run": None,
            "words_ready": False,
            "article_ready": False,
            "audio_ready": False,
            "status": None,
            "degraded": 0,
            "error": None,
        }
    if snap is not None and snap.get("status"):
        status = snap.get("status")
        degraded = snap.get("degraded", row.get("degraded", 0) if row else 0)
        error = snap.get("error") or (row.get("error") if row else None)
        words_ready = bool(flags.get("words_ready") or (row and row.get("words_ready_at")))
        article_ready = bool(flags.get("article_ready") or (row and row.get("article_ready_at")))
        audio_ready = bool(flags.get("audio_ready") or (row and row.get("audio_ready_at")))
    else:
        status = (row or {}).get("status")
        degraded = (row or {}).get("degraded", 0) or 0
        error = (row or {}).get("error")
        words_ready = bool((row or {}).get("words_ready_at"))
        article_ready = bool((row or {}).get("article_ready_at"))
        audio_ready = bool((row or {}).get("audio_ready_at"))

    return {
        "run": row,
        "words_ready": words_ready,
        "article_ready": article_ready,
        "audio_ready": audio_ready,
        "status": status,
        "degraded": int(degraded or 0),
        "error": error,
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/today/prepare")
async def prepare_today(
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Idempotent: return existing job for today if one is queued/running."""
    reg = _registry(request)
    user_id = int(user["id"])
    today = _today_iso()

    await _enforce_prepare_quota(user_id, today)

    get_or_create = getattr(reg, "get_or_create_for_today", None)
    job = None
    if callable(get_or_create):
        try:
            job = await get_or_create(user_id)
        except Exception as exc:
            logger.warning("get_or_create_for_today failed user=%s: %s", user_id, exc)
            job = None

    if job is None:
        # Fall back to enqueue if registry doesn't expose get_or_create.
        enqueue = getattr(reg, "enqueue", None)
        if not callable(enqueue):
            raise HTTPException(status_code=503, detail="今日学习包服务未就绪")
        job = await enqueue(
            user_id=user_id,
            plan_date=today,
            priority="instant",
            reason="manual_prepare",
        )

    return {"job": _job_snapshot(reg, job)}


@router.get("/today/state")
async def get_today_state(
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    user_id = int(user["id"])
    today = _today_iso()
    reg = getattr(request.app.state, "agent_jobs", None)

    snap: Optional[dict] = None
    if reg is not None:
        # Prefer the in-memory job if present (fresher than the DB row).
        get_inflight = getattr(reg, "get_inflight", None)
        job = None
        if callable(get_inflight):
            try:
                job = get_inflight(user_id, today)
            except Exception:
                job = None
        if job is None:
            inflight = getattr(reg, "_user_inflight", None)
            jobs_map = getattr(reg, "_jobs", None)
            if isinstance(inflight, dict) and isinstance(jobs_map, dict):
                job_id = inflight.get(user_id)
                if job_id and job_id in jobs_map:
                    cand = jobs_map[job_id]
                    if getattr(cand, "plan_date", None) == today:
                        job = cand
        if job is not None:
            snap = _job_snapshot(reg, job)

    row = await _load_run_row(user_id, today)
    return _row_to_state(row, snap)


@router.get("/today/stream")
async def stream_today(
    request: Request,
    user: dict = Depends(get_current_user),
) -> StreamingResponse:
    """SSE stream of agent job lifecycle events for the current user."""
    reg = _registry(request)
    user_id = int(user["id"])

    subscribe = getattr(reg, "subscribe", None)
    unsubscribe = getattr(reg, "unsubscribe", None)
    if not callable(subscribe):
        raise HTTPException(status_code=503, detail="今日学习包流式服务未就绪")

    queue: asyncio.Queue = subscribe(user_id)

    # Capture history snapshot BEFORE awaiting so newcomers see backlog.
    history: list[dict] = []
    today = _today_iso()
    row = await _load_run_row(user_id, today)
    if row:
        history.append({
            "type": "state",
            "run_id": row.get("id"),
            "user_id": user_id,
            "plan_date": today,
            "data": {
                "status": row.get("status"),
                "words_ready": bool(row.get("words_ready_at")),
                "article_ready": bool(row.get("article_ready_at")),
                "audio_ready": bool(row.get("audio_ready_at")),
                "degraded": row.get("degraded", 0),
            },
        })

    async def event_generator():
        try:
            for event in history:
                if await request.is_disconnected():
                    return
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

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
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                if isinstance(event, dict) and event.get("type") in {"complete", "failed", "blocked"}:
                    # Client decides whether to close, but we don't terminate
                    # the stream so reconnects on the same job still work.
                    pass
        finally:
            if callable(unsubscribe):
                try:
                    unsubscribe(user_id, queue)
                except Exception as exc:
                    logger.debug("unsubscribe failed: %s", exc)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/today/words")
async def get_today_words(
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    user_id = int(user["id"])
    today = _today_iso()
    async with get_db() as db:
        async with db.execute(
            """
            SELECT id, word, source, priority, picked_reason,
                   completed_at, skipped_at, deleted_at
            FROM agent_daily_words
            WHERE user_id = ? AND plan_date = ?
            ORDER BY priority DESC, id ASC
            """,
            (user_id, today),
        ) as cur:
            rows = await cur.fetchall()

    words = [
        {
            "id": int(r["id"]),
            "word": r["word"],
            "source": r["source"],
            "priority": float(r["priority"] or 0.0),
            "picked_reason": r["picked_reason"],
            "completed_at": r["completed_at"],
            "skipped_at": r["skipped_at"],
            "deleted_at": r["deleted_at"],
        }
        for r in rows
    ]
    return {"plan_date": today, "words": words}


@router.get("/today/article")
async def get_today_article(
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Return today's agent article. 5-minute grace after expiration → 410.

    Side effect: bump ``user_daily_stats.agent_article_read`` once per day
    when the user successfully reads the article. We bump on GET (not on
    article_finish) so reads count even when the user just opens & scans.
    """
    user_id = int(user["id"])
    today = _today_iso()

    run = await _load_run_row(user_id, today)
    if run and run.get("status") == "expired":
        # Grace window: complete_at + 5 minutes.
        complete_at = run.get("complete_at")
        if complete_at:
            try:
                ts = datetime.fromisoformat(str(complete_at).replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                grace_end = ts + timedelta(minutes=5)
                if datetime.now(timezone.utc) > grace_end:
                    raise HTTPException(status_code=410, detail="今日学习包已过期")
            except HTTPException:
                raise
            except Exception:
                # If we can't parse the timestamp, err on the side of allowing the read.
                pass

    async with get_db() as db:
        async with db.execute(
            """
            SELECT id, user_id, plan_date, title, content, translation,
                   words, genre, theme, word_level, tts_voice, audio_path,
                   audio_pending, thumb_up, feedback_text, regenerated_count,
                   created_at
            FROM daily_agent_articles
            WHERE user_id = ? AND plan_date = ?
            """,
            (user_id, today),
        ) as cur:
            row = await cur.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="今日文章尚未就绪")

    article = dict(row)
    # Article body was cleared by regenerate — treat as not-ready until the
    # orchestrator finishes writing the new draft.
    if not article.get("title") and not article.get("content"):
        raise HTTPException(status_code=404, detail="今日文章正在重新生成中")
    try:
        article["words"] = json.loads(article.get("words") or "[]")
    except (json.JSONDecodeError, TypeError):
        article["words"] = []
    article["audio_pending"] = bool(article.get("audio_pending"))

    # Best-effort: bump agent_article_read once per day on first GET.
    try:
        already = await daily_stats.already_incremented_today(user_id, "agent_article_read")
        if not already:
            await _incr_agent_article_read(user_id)
    except Exception as exc:
        logger.debug("agent_article_read increment failed user=%s: %s", user_id, exc)

    return article


async def _incr_agent_article_read(user_id: int) -> None:
    """UPSERT user_daily_stats.agent_article_read += 1 for today (Shanghai)."""
    today = _today_iso()
    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO user_daily_stats (user_id, stat_date, agent_article_read)
            VALUES (?, ?, 1)
            ON CONFLICT(user_id, stat_date) DO UPDATE SET
                agent_article_read = COALESCE(agent_article_read, 0) + 1
            """,
            (user_id, today),
        )
        await db.commit()
    # Trigger task auto-claim — daily_agent_article may now be eligible.
    try:
        from services import tasks as tasks_service
        await tasks_service.auto_check_and_claim(user_id)
    except Exception as exc:
        logger.debug("auto_check_and_claim after agent_article_read failed: %s", exc)


@router.get("/today/article/audio")
async def get_today_article_audio(
    user: dict = Depends(get_current_user),
) -> FileResponse:
    """Stream the today-article audio file (``data/audio/daily_<id>.wav``).

    Frontend audio elements can't carry the JWT header, so this route
    authenticates via the existing cookie/bearer dependency and serves the
    file from disk. 404 if the audio is still pending or already deleted.
    """
    user_id = int(user["id"])
    today = _today_iso()
    async with get_db() as db:
        async with db.execute(
            "SELECT id, audio_path, audio_pending FROM daily_agent_articles "
            "WHERE user_id = ? AND plan_date = ?",
            (user_id, today),
        ) as cur:
            row = await cur.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="今日文章不存在")
    if not row["audio_path"] or row["audio_pending"]:
        raise HTTPException(status_code=404, detail="今日音频尚未就绪")

    article_id = int(row["id"])
    audio_file = os.path.join(AUDIO_DIR, f"daily_{article_id}.wav")
    if not os.path.exists(audio_file):
        raise HTTPException(status_code=404, detail="今日音频文件丢失")

    return FileResponse(
        audio_file,
        media_type="audio/wav",
        filename=f"daily_{article_id}.wav",
        headers={"Content-Disposition": f"inline; filename=daily_{article_id}.wav"},
    )


@router.post("/today/feedback")
async def submit_today_feedback(
    body: FeedbackRequest,
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    user_id = int(user["id"])
    today = _today_iso()

    async with get_db() as db:
        async with db.execute(
            "SELECT id FROM daily_agent_articles WHERE user_id = ? AND plan_date = ?",
            (user_id, today),
        ) as cur:
            row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="今日文章尚未就绪")
        article_id = int(row["id"])

        await db.execute(
            """
            UPDATE daily_agent_articles
            SET thumb_up = ?, feedback_text = ?
            WHERE id = ?
            """,
            (int(body.thumb_up), body.text, article_id),
        )

        event_type = "article_thumb_up" if body.thumb_up == 1 else "article_thumb_down"
        payload_json: Optional[str] = None
        if body.text:
            try:
                payload_json = json.dumps({"text": body.text}, ensure_ascii=False)
            except (TypeError, ValueError):
                payload_json = None

        try:
            await db.execute(
                """
                INSERT INTO user_study_events
                    (user_id, plan_date, word, event_type, response_ms, payload)
                VALUES (?, ?, NULL, ?, NULL, ?)
                """,
                (user_id, today, event_type, payload_json),
            )
        except Exception as exc:
            logger.warning("user_study_events feedback insert failed: %s", exc)
        await db.commit()

    # Auto-claim — daily_agent_perfect needs thumb_up=1.
    try:
        from services import tasks as tasks_service
        await tasks_service.auto_check_and_claim(user_id)
    except Exception as exc:
        logger.debug("auto_check_and_claim after feedback failed: %s", exc)

    return {"ok": True}


@router.post("/today/regenerate")
async def regenerate_today(
    request: Request,
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Enqueue a fresh instant job. New run overwrites current article.

    Contract:
      - First 3 regenerates per user per day are free.
      - Beyond 3 costs 100 points per regenerate.
      - Points are deducted BEFORE enqueue; refunded if enqueue fails.
    """
    reg = _registry(request)
    user_id = int(user["id"])
    today = _today_iso()

    enqueue = getattr(reg, "enqueue", None)
    if not callable(enqueue):
        raise HTTPException(status_code=503, detail="今日学习包服务未就绪")

    # Check current regenerated_count
    async with get_db() as db:
        async with db.execute(
            "SELECT COALESCE(regenerated_count, 0) FROM daily_agent_articles "
            "WHERE user_id = ? AND plan_date = ?",
            (user_id, today),
        ) as cur:
            row = await cur.fetchone()
    prior_regen = int(row[0]) if row and row[0] else 0

    # First 3 regenerates per day are free; beyond that costs 100 points.
    points_deducted = False
    ref_id = f"regen:{user_id}:{today}"
    if prior_regen >= 3:
        from services import points as points_service
        try:
            await points_service.deduct_points(
                user_id=user_id,
                points=100,
                source="agent",
                ref_id=ref_id,
            )
            points_deducted = True
        except ValueError as exc:
            msg = str(exc)
            if "积分不足" in msg or "insufficient" in msg.lower():
                raise HTTPException(status_code=402, detail="积分不足 (需要 100)")
            raise HTTPException(status_code=400, detail=msg)

    # Best-effort: bump regenerated_count and clear stale article body so the
    # frontend won't show the old text while the new article is generating.
    try:
        async with get_db() as db:
            await db.execute(
                """
                UPDATE daily_agent_articles
                SET regenerated_count = COALESCE(regenerated_count, 0) + 1,
                    title = '',
                    content = '',
                    translation = '',
                    words = '[]',
                    genre = '',
                    theme = '',
                    word_level = '',
                    tts_voice = NULL,
                    audio_path = NULL,
                    audio_pending = 1,
                    thumb_up = NULL,
                    feedback_text = NULL
                WHERE user_id = ? AND plan_date = ?
                """,
                (user_id, today),
            )
            await db.commit()
    except Exception as exc:
        logger.debug("regenerated_count bump + clear article failed: %s", exc)

    try:
        job = await enqueue(
            user_id=user_id,
            plan_date=today,
            priority="instant",
            reason="regenerate",
        )
    except Exception as exc:
        # Refund points if deducted, and roll back the regen counter.
        logger.warning(
            "regenerate enqueue failed user=%s: %s — refunding if needed",
            user_id,
            exc,
        )
        if points_deducted:
            try:
                await points_service.grant_points(
                    user_id=user_id,
                    points=100,
                    source="agent",
                    ref_id=f"refund:{ref_id}",
                )
            except Exception as refund_exc:
                logger.error("regenerate refund failed user=%s: %s", user_id, refund_exc)
        try:
            async with get_db() as db:
                await db.execute(
                    """
                    UPDATE daily_agent_articles
                    SET regenerated_count = MAX(COALESCE(regenerated_count, 0) - 1, 0)
                    WHERE user_id = ? AND plan_date = ?
                    """,
                    (user_id, today),
                )
                await db.commit()
        except Exception:
            pass
        raise HTTPException(status_code=503, detail="换文章排队失败, 已退还积分")

    return {"job": _job_snapshot(reg, job)}


@router.post("/event")
async def post_study_event(
    body: EventRequest,
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    user_id = int(user["id"])
    today = _today_iso()

    if body.event_type not in _ALLOWED_EVENT_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的事件类型: {body.event_type}")

    payload_json: Optional[str] = None
    if body.payload is not None:
        try:
            payload_json = json.dumps(body.payload, ensure_ascii=False)
        except (TypeError, ValueError):
            payload_json = None

    async with get_db() as db:
        try:
            await db.execute(
                """
                INSERT INTO user_study_events
                    (user_id, plan_date, word, event_type, response_ms, payload)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, today, body.word, body.event_type, body.response_ms, payload_json),
            )
            await db.commit()
        except aiosqlite.IntegrityError as exc:
            logger.warning("user_study_events insert IntegrityError: %s", exc)
        except Exception as exc:
            logger.warning("user_study_events insert failed: %s", exc)

    # If the event is article_finish, also bump agent_article_read (idempotent
    # per-day). The article GET handler is the primary trigger; this catches
    # the case where the client only emits the finish event (e.g. re-reading
    # an already-cached article).
    if body.event_type == "article_finish":
        try:
            already = await daily_stats.already_incremented_today(user_id, "agent_article_read")
            if not already:
                await _incr_agent_article_read(user_id)
        except Exception as exc:
            logger.debug("agent_article_read on article_finish failed: %s", exc)

    return {"ok": True}


# ---------------------------------------------------------------------------
# Topic-mute / pause endpoints (v3 §4)
# ---------------------------------------------------------------------------

def _parse_temp_blacklist(raw: Optional[str]) -> dict[str, str]:
    """Parse ``users.agent_topic_temp_blacklist`` into {topic: ISO-expires-at}.

    Best-effort: returns ``{}`` on parse error or unexpected shape.
    """
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in parsed.items():
        if isinstance(k, str) and isinstance(v, str):
            out[k] = v
    return out


def _prune_expired_topics(mute_map: dict[str, str]) -> dict[str, str]:
    """Drop topics whose expires_at is in the past."""
    now_utc = datetime.now(timezone.utc)
    out: dict[str, str] = {}
    for topic, expires_at in mute_map.items():
        try:
            ts = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if ts > now_utc:
            out[topic] = expires_at
    return out


@router.post("/today/topic-mute")
async def topic_mute(
    body: TopicMuteRequest,
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Add ``body.topic`` to the user's temp blacklist for ``body.days`` days."""
    user_id = int(user["id"])
    topic = body.topic.strip()
    if not topic:
        raise HTTPException(status_code=400, detail="题材不能为空")

    expires_at = datetime.now(timezone.utc) + timedelta(days=int(body.days))
    expires_iso = expires_at.isoformat()

    async with get_db() as db:
        async with db.execute(
            "SELECT agent_topic_temp_blacklist FROM users WHERE id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="账号不存在")
        raw = row[0] if not isinstance(row, dict) else row.get("agent_topic_temp_blacklist")
        mute_map = _prune_expired_topics(_parse_temp_blacklist(raw))
        mute_map[topic] = expires_iso
        new_json = json.dumps(mute_map, ensure_ascii=False)
        await db.execute(
            "UPDATE users SET agent_topic_temp_blacklist = ? WHERE id = ?",
            (new_json, user_id),
        )
        await db.commit()

    return {"ok": True, "topic": topic, "expires_at": expires_iso}


@router.post("/today/topic-unmute")
async def topic_unmute(
    body: TopicUnmuteRequest,
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Remove ``body.topic`` from the user's temp blacklist."""
    user_id = int(user["id"])
    topic = body.topic.strip()
    if not topic:
        raise HTTPException(status_code=400, detail="题材不能为空")

    async with get_db() as db:
        async with db.execute(
            "SELECT agent_topic_temp_blacklist FROM users WHERE id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="账号不存在")
        raw = row[0] if not isinstance(row, dict) else row.get("agent_topic_temp_blacklist")
        mute_map = _prune_expired_topics(_parse_temp_blacklist(raw))
        existed = topic in mute_map
        mute_map.pop(topic, None)
        new_json = json.dumps(mute_map, ensure_ascii=False) if mute_map else None
        await db.execute(
            "UPDATE users SET agent_topic_temp_blacklist = ? WHERE id = ?",
            (new_json, user_id),
        )
        await db.commit()

    return {"ok": True, "topic": topic, "removed": existed}


@router.post("/today/pause")
async def pause_today(
    body: PauseRequest,
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Pause agent learning packs for ``body.days`` days."""
    user_id = int(user["id"])
    pause_until = datetime.now(timezone.utc) + timedelta(days=int(body.days))
    pause_iso = pause_until.isoformat()

    async with get_db() as db:
        await db.execute(
            "UPDATE users SET agent_pause_until = ? WHERE id = ?",
            (pause_iso, user_id),
        )
        await db.commit()

    return {"ok": True, "pause_until": pause_iso}


@router.post("/today/resume")
async def resume_today(
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Clear ``users.agent_pause_until``."""
    user_id = int(user["id"])
    async with get_db() as db:
        await db.execute(
            "UPDATE users SET agent_pause_until = NULL WHERE id = ?",
            (user_id,),
        )
        await db.commit()

    return {"ok": True}
