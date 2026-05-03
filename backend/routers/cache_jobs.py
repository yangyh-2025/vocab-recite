"""Admin routes for the cache-preheat job registry.

Replaces the old per-request streaming endpoints in `cache.py` and
`admin_wordbooks.py`. The worker is decoupled from the HTTP request: closing
the browser only unsubscribes the SSE stream, the job keeps running on the
event loop.

Endpoints (all behind get_current_admin):
    POST /api/admin/cache-jobs/start    - body {scope, words?, book_id?}
    POST /api/admin/cache-jobs/stop     - signal cancel
    GET  /api/admin/cache-jobs/current  - snapshot of running or last job
    GET  /api/admin/cache-jobs/stream   - SSE fan-out from the active job
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from database import get_db
from deps import get_current_admin
from services.cache_jobs import (
    CacheJobRegistry,
    CachePreheatJob,
    JobConflictError,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/cache-jobs", tags=["admin-cache-jobs"])


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class CacheJobStartRequest(BaseModel):
    scope: str = Field(..., description="'admin-batch' or 'wordbook'")
    words: Optional[list[str]] = None
    book_id: Optional[int] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _registry(request: Request) -> CacheJobRegistry:
    reg = getattr(request.app.state, "cache_jobs", None)
    if reg is None:
        raise HTTPException(status_code=500, detail="缓存任务注册表未初始化")
    return reg


def _conflict_payload(reg: CacheJobRegistry, job: CachePreheatJob) -> dict:
    return {"detail": "已有任务在运行", "job": reg.snapshot(job)}


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/start")
async def start_cache_job(
    body: CacheJobStartRequest,
    request: Request,
    _: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    reg = _registry(request)

    if body.scope == "admin-batch":
        words = body.words or []
        try:
            job = await reg.start_admin_batch(words)
        except JobConflictError as exc:
            raise HTTPException(status_code=409, detail=_conflict_payload(reg, exc.current_job))
        return {"job": reg.snapshot(job)}

    if body.scope == "wordbook":
        if body.book_id is None:
            raise HTTPException(status_code=400, detail="缺少 book_id")
        async with get_db() as db:
            async with db.execute(
                "SELECT name FROM word_books WHERE id = ?", (body.book_id,)
            ) as cur:
                row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="词书不存在")
        book_name = row["name"]
        try:
            job = await reg.start_wordbook(body.book_id, book_name)
        except JobConflictError as exc:
            raise HTTPException(status_code=409, detail=_conflict_payload(reg, exc.current_job))
        return {"job": reg.snapshot(job)}

    raise HTTPException(status_code=400, detail=f"不支持的 scope: {body.scope}")


@router.post("/stop")
async def stop_cache_job(
    request: Request,
    _: dict = Depends(get_current_admin),
) -> dict[str, bool]:
    reg = _registry(request)
    stopped = await reg.stop()
    return {"stopped": stopped}


@router.get("/current")
async def get_current_cache_job(
    request: Request,
    _: dict = Depends(get_current_admin),
) -> dict[str, Any]:
    reg = _registry(request)
    if reg.current is not None:
        return {"job": reg.snapshot(reg.current)}
    if reg.last is not None:
        return {"job": reg.snapshot(reg.last), "is_last": True}
    return {"job": None}


@router.get("/stream")
async def stream_cache_job(
    request: Request,
    _: dict = Depends(get_current_admin),
) -> StreamingResponse:
    reg = _registry(request)
    job = reg.current
    if job is None:
        raise HTTPException(status_code=404, detail="当前没有正在运行的任务")

    queue = reg.subscribe(job)
    # Capture history snapshot BEFORE we start awaiting events from the queue
    # so newcomers see the full ring buffer even if the worker pushed more
    # since subscribe().
    history = list(job.events)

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
                    # SSE comment line keeps the connection alive without
                    # firing the client's `data` handler.
                    yield ": ping\n\n"
                    continue
                except asyncio.CancelledError:
                    return
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                if event.get("done"):
                    return
        finally:
            reg.unsubscribe(job, queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
