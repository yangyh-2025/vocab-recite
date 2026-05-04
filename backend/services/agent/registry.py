"""AgentJobRegistry — priority-queued, per-user-deduped job registry.

Mirrors the architectural shape of :mod:`services.cache_jobs.CacheJobRegistry`:

* Workers run as ``asyncio.create_task`` coroutines on the FastAPI event loop —
  HTTP/SSE lifetimes are decoupled from the worker lifetime.
* SSE subscribers attach/detach via per-user fan-out queues.
* Cancellation is real: each job carries an ``asyncio.Event`` that the
  orchestrator polls before each blocking call, plus ``task.cancel()`` for
  immediate shutdown.

Differences vs CacheJobRegistry (per spec §4):

* Three :class:`asyncio.PriorityQueue` instances keyed by priority name —
  ``instant`` > ``plan_change`` > ``cron``. The dispatcher drains them in that
  strict order.
* Single global ``asyncio.Semaphore(GLOBAL_CONCURRENCY)`` instead of a
  per-batch semaphore — at most 5 orchestrators run concurrently across all
  three queues.
* Per-user dedup: at most one in-flight job per ``(user_id, plan_date)``.
  Calling :meth:`enqueue` for an already-enqueued user returns the existing
  job rather than queueing a duplicate.
* Pre-emption: ``instant`` arriving for a user with a queued ``cron`` job
  marks the queued cron row as ``superseded`` (status='failed',
  degrade_reason='superseded_by_instant') and lets the instant one run.
* SSE fan-out keyed by ``user_id`` so each user only sees their own events;
  there's no global subscriber list.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import time
import uuid
from collections import deque
from typing import Optional

import aiosqlite

from database import get_db
from services.agent.types import AgentJob

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

GLOBAL_CONCURRENCY = 5
SUBSCRIBER_QUEUE_CAP = 200
RING_BUFFER_CAP = 200  # per-user

# Priority order — lower int wins. Used in the (priority, sequence, job)
# tuples we put into PriorityQueue.
_PRIORITY_INTS: dict[str, int] = {
    "instant": 0,
    "plan_change": 1,
    "cron": 2,
}

# Polling interval used by the dispatcher when all queues are empty. Kept
# small so shutdown is responsive without busy-looping.
_DISPATCHER_IDLE_POLL = 0.2


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

class AgentJobRegistry:
    """Process-singleton priority-queued registry of agent jobs."""

    GLOBAL_CONCURRENCY = GLOBAL_CONCURRENCY

    def __init__(self) -> None:
        # PriorityQueues sort tuples lexicographically; we push
        # ``(priority_int, sequence, job)`` so equal-priority items keep FIFO
        # order via the monotonic sequence counter.
        self._queues: dict[str, asyncio.PriorityQueue] = {
            "instant": asyncio.PriorityQueue(),
            "plan_change": asyncio.PriorityQueue(),
            "cron": asyncio.PriorityQueue(),
        }
        # Drain order — strictly highest priority first.
        self._drain_order: tuple[str, ...] = ("instant", "plan_change", "cron")

        self._sem = asyncio.Semaphore(self.GLOBAL_CONCURRENCY)

        # job_id → AgentJob
        self._jobs: dict[str, AgentJob] = {}

        # (user_id, plan_date) → job_id; one in-flight job per user/day.
        # Keying by (user_id, plan_date) lets a user have parallel jobs only
        # if they cross a date boundary (which only matters in tests/clock
        # skew scenarios).
        self._user_inflight: dict[tuple[int, str], str] = {}

        # SSE fan-out: user_id → list[Queue]. Each queue receives broadcast
        # events for that user.
        self._subscribers: dict[int, list[asyncio.Queue]] = {}

        # Global SSE fan-out — admin dashboards receive every user's events.
        # Each entry is an asyncio.Queue with cap SUBSCRIBER_QUEUE_CAP. We
        # use a set so unsubscribe is O(1) regardless of order.
        self._global_subscribers: set[asyncio.Queue] = set()

        # Per-user ring buffer of recent events so SSE reconnects can replay
        # what they missed. Keyed by user_id.
        self._history: dict[int, deque] = {}

        self._lock = asyncio.Lock()
        self._sequence = itertools.count()
        self._running = False
        self._stop_event = asyncio.Event()
        self._dispatcher_task: Optional[asyncio.Task] = None
        # In-flight orchestrator tasks (so shutdown can cancel them).
        self._inflight_tasks: set[asyncio.Task] = set()

    # ------------------------------------------------------------------ start

    async def start(self) -> None:
        """Spawn the dispatcher loop. Idempotent."""
        if self._running:
            return
        self._running = True
        self._stop_event.clear()
        self._dispatcher_task = asyncio.create_task(self._dispatch_loop())
        logger.info("AgentJobRegistry started (concurrency=%d)", self.GLOBAL_CONCURRENCY)

    # --------------------------------------------------------------- shutdown

    async def shutdown(self) -> None:
        """Cancel the dispatcher + all in-flight jobs, drain queues, close subs."""
        if not self._running:
            return
        logger.info("AgentJobRegistry shutting down…")
        self._running = False
        self._stop_event.set()

        # Cancel dispatcher first so no new jobs enter the inflight set.
        if self._dispatcher_task is not None and not self._dispatcher_task.done():
            self._dispatcher_task.cancel()
            try:
                await self._dispatcher_task
            except (asyncio.CancelledError, Exception):
                pass

        # Cancel every in-flight orchestrator task.
        for t in list(self._inflight_tasks):
            if not t.done():
                t.cancel()
        # Wait for them to settle (best-effort).
        if self._inflight_tasks:
            await asyncio.gather(*self._inflight_tasks, return_exceptions=True)
        self._inflight_tasks.clear()

        # Drain queues (so future restart starts fresh).
        for q in self._queues.values():
            while not q.empty():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    break

        # Close subscriber queues by pushing a sentinel.
        for uid, subs in list(self._subscribers.items()):
            for q in list(subs):
                try:
                    q.put_nowait({"type": "shutdown"})
                except asyncio.QueueFull:
                    pass
            subs.clear()
        self._subscribers.clear()

        # Notify admin-global subscribers of shutdown, then clear them too.
        for gq in list(self._global_subscribers):
            try:
                gq.put_nowait({"type": "shutdown"})
            except asyncio.QueueFull:
                pass
            except Exception:  # pragma: no cover - defensive
                pass
        self._global_subscribers.clear()

        logger.info("AgentJobRegistry shutdown complete")

    # ----------------------------------------------------------------- enqueue

    async def enqueue(
        self,
        *,
        user_id: int,
        plan_date: str,
        priority: str,
        reason: str = "",
    ) -> AgentJob:
        """Enqueue a new job (or return an in-flight one for dedup).

        Pre-emption: if ``priority='instant'`` arrives for a user whose only
        in-flight job is a queued ``cron`` (still in 'queued' status, never
        started), we mark the cron row as ``superseded`` and let the instant
        one through.
        """
        if priority not in _PRIORITY_INTS:
            raise ValueError(f"unknown priority: {priority!r}")

        async with self._lock:
            key = (user_id, plan_date)
            existing_job_id = self._user_inflight.get(key)
            if existing_job_id is not None:
                existing = self._jobs.get(existing_job_id)
                if existing is not None and existing.status not in {
                    "complete",
                    "failed",
                    "expired",
                }:
                    # Pre-emption: instant beats a queued cron for the same user.
                    if priority == "instant" and (
                        existing.priority == "cron"
                        and existing.status == "queued"
                    ):
                        await self._supersede_locked(existing, reason="superseded_by_instant")
                        # fall through to enqueue the new instant one
                    else:
                        # Dedup: hand back the existing job.
                        return existing

            job = AgentJob(
                job_id=uuid.uuid4().hex,
                user_id=user_id,
                plan_date=plan_date,
                priority=priority,
                reason=reason or priority,
                status="queued",
            )
            self._jobs[job.job_id] = job
            self._user_inflight[key] = job.job_id

            # Persist the agent_daily_runs row early so a crash leaves a trail.
            try:
                await self._upsert_run_row(job)
            except Exception as exc:  # pragma: no cover - defensive
                logger.exception("agent_daily_runs upsert failed: %s", exc)

            seq = next(self._sequence)
            self._queues[priority].put_nowait((_PRIORITY_INTS[priority], seq, job))

        # Broadcast outside the lock.
        self.broadcast(
            user_id,
            {
                "type": "queued",
                "user_id": user_id,
                "plan_date": plan_date,
                "data": self.snapshot(job),
            },
        )
        logger.info(
            "agent job enqueued user=%s date=%s priority=%s reason=%s job=%s",
            user_id,
            plan_date,
            priority,
            reason,
            job.job_id,
        )
        return job

    async def get_or_create_for_today(self, user_id: int) -> AgentJob:
        """Return the user's job for today, creating an instant one if absent."""
        plan_date = _today_shanghai_iso()
        async with self._lock:
            key = (user_id, plan_date)
            existing_job_id = self._user_inflight.get(key)
            if existing_job_id is not None:
                existing = self._jobs.get(existing_job_id)
                if existing is not None and existing.status not in {
                    "complete",
                    "failed",
                    "expired",
                }:
                    return existing
        # No live in-memory job — try to find a complete/expired DB row first.
        row = await self._read_run_row(user_id, plan_date)
        if row and row["status"] in ("complete", "article_ready", "words_ready"):
            # Already done — synthesize a job snapshot for callers that want
            # ``snapshot()``. We don't re-enqueue.
            job = AgentJob(
                job_id=uuid.uuid4().hex,
                user_id=user_id,
                plan_date=plan_date,
                priority=row["priority"] or "cron",
                reason="rehydrate",
                status=row["status"],
                run_id=row["id"],
                article_id=row["article_id"],
            )
            job.flags["words_ready"] = bool(row["words_ready_at"])
            job.flags["article_ready"] = bool(row["article_ready_at"])
            job.flags["audio_ready"] = bool(row["audio_ready_at"])
            return job
        return await self.enqueue(
            user_id=user_id,
            plan_date=plan_date,
            priority="instant",
            reason="get_or_create_for_today",
        )

    # ---------------------------------------------------------------- snapshot

    def snapshot(self, job: Optional[AgentJob]) -> Optional[dict]:
        if job is None:
            return None
        return {
            "job_id": job.job_id,
            "user_id": job.user_id,
            "plan_date": job.plan_date,
            "priority": job.priority,
            "status": job.status,
            "reason": job.reason,
            "flags": dict(job.flags),
            "run_id": job.run_id,
            "article_id": job.article_id,
            "llm_tokens": job.llm_tokens,
            "tts_chars": job.tts_chars,
            "degraded": job.degraded,
            "degrade_reason": job.degrade_reason,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "error": job.error,
        }

    def queue_lengths(self) -> dict[str, int]:
        """Cheap read of the three queues, useful for admin endpoints."""
        return {name: q.qsize() for name, q in self._queues.items()}

    # -------------------------------------------------------- subscribe / SSE

    def subscribe(self, user_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_CAP)
        self._subscribers.setdefault(user_id, []).append(q)
        return q

    def unsubscribe(self, user_id: int, q: asyncio.Queue) -> None:
        subs = self._subscribers.get(user_id)
        if not subs:
            return
        try:
            subs.remove(q)
        except ValueError:
            pass
        if not subs:
            self._subscribers.pop(user_id, None)

    def subscribe_global(self) -> asyncio.Queue:
        """Register an admin-global subscriber and return its queue.

        The queue receives every per-user broadcast event (with ``user_id``
        already populated by :meth:`broadcast`). Caller is responsible for
        invoking :meth:`unsubscribe_global` when done — typically inside a
        ``try/finally`` around an SSE generator.
        """
        q: asyncio.Queue = asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_CAP)
        self._global_subscribers.add(q)
        return q

    def unsubscribe_global(self, q: asyncio.Queue) -> None:
        self._global_subscribers.discard(q)

    def history(self, user_id: int) -> list[dict]:
        """Return a snapshot of recent broadcast events for this user.

        Useful for SSE re-connects so a freshly-attached subscriber sees
        what it missed (mirrors CacheJobRegistry's ring-buffer pattern).
        """
        ring = self._history.get(user_id)
        if ring is None:
            return []
        return list(ring)

    def broadcast(self, user_id: int, event: dict) -> None:
        """Append to per-user ring buffer + fanout to that user's subscribers."""
        ring = self._history.setdefault(user_id, deque(maxlen=RING_BUFFER_CAP))
        ring.append(event)
        # Ensure user_id is present on the event dict so admin-global
        # subscribers can route/group by user without an out-of-band hint.
        if "user_id" not in event:
            try:
                event["user_id"] = user_id
            except Exception:  # pragma: no cover - event might be frozen
                pass
        # Fan out to admin-global subscribers first; they want every event.
        if self._global_subscribers:
            for gq in list(self._global_subscribers):
                try:
                    gq.put_nowait(event)
                except asyncio.QueueFull:
                    # Don't block the broadcast hot path on a slow admin
                    # consumer; drop and continue.
                    pass
                except Exception:  # pragma: no cover - defensive
                    pass
        subs = self._subscribers.get(user_id)
        if not subs:
            return
        for q in list(subs):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                # Drop oldest, push resync marker, then the event. If still
                # full, give up on this subscriber.
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    q.put_nowait({"type": "resync"})
                    q.put_nowait(event)
                except asyncio.QueueFull:
                    logger.warning(
                        "agent SSE queue full after resync; dropping event for user=%s",
                        user_id,
                    )

    # ------------------------------------------------------------- DB helpers

    async def _upsert_run_row(self, job: AgentJob) -> None:
        """INSERT (or fetch existing) ``agent_daily_runs`` row.

        UNIQUE(user_id, plan_date) makes this safe under the lock — a
        concurrent insert from the scheduler would raise IntegrityError and
        we simply re-read the existing row's id.
        """
        async with get_db() as db:
            try:
                cursor = await db.execute(
                    "INSERT INTO agent_daily_runs (user_id, plan_date, status, priority) "
                    "VALUES (?, ?, ?, ?)",
                    (job.user_id, job.plan_date, "queued", job.priority),
                )
                await db.commit()
                job.run_id = cursor.lastrowid
            except aiosqlite.IntegrityError:
                async with db.execute(
                    "SELECT id, status FROM agent_daily_runs "
                    "WHERE user_id = ? AND plan_date = ?",
                    (job.user_id, job.plan_date),
                ) as cur:
                    row = await cur.fetchone()
                if row:
                    job.run_id = int(row["id"])
                    # If the existing row was already 'expired' or 'failed',
                    # bump it back to 'queued' so the orchestrator picks up.
                    if row["status"] in ("expired", "failed"):
                        await db.execute(
                            "UPDATE agent_daily_runs "
                            "SET status='queued', priority=?, error=NULL, "
                            "    degrade_reason=NULL, degraded=0 "
                            "WHERE id=?",
                            (job.priority, job.run_id),
                        )
                        await db.commit()

    async def _read_run_row(
        self, user_id: int, plan_date: str
    ) -> Optional[dict]:
        async with get_db() as db:
            async with db.execute(
                "SELECT * FROM agent_daily_runs WHERE user_id = ? AND plan_date = ?",
                (user_id, plan_date),
            ) as cur:
                row = await cur.fetchone()
        if not row:
            return None
        return dict(row)

    async def _supersede_locked(self, job: AgentJob, *, reason: str) -> None:
        """Mark a queued cron job as superseded.

        Caller must hold ``self._lock``. The job is left in the queue (we'd
        need a custom heap to remove it), but the dispatcher will skip it on
        dequeue because status != 'queued'.
        """
        job.status = "failed"
        job.degraded = max(job.degraded, 1)
        job.degrade_reason = reason
        job.error = reason
        job.finished_at = time.time()
        try:
            async with get_db() as db:
                await db.execute(
                    "UPDATE agent_daily_runs "
                    "SET status='failed', degraded=?, degrade_reason=?, error=? "
                    "WHERE id=?",
                    (job.degraded, reason, reason, job.run_id),
                )
                await db.commit()
        except Exception:
            logger.exception("supersede DB update failed for job=%s", job.job_id)
        # Free the per-user slot so the new instant job can take it.
        self._user_inflight.pop((job.user_id, job.plan_date), None)
        # Best-effort broadcast.
        self.broadcast(
            job.user_id,
            {
                "type": "failed",
                "user_id": job.user_id,
                "plan_date": job.plan_date,
                "data": {"reason": reason, "job_id": job.job_id},
            },
        )

    # ------------------------------------------------------------- dispatcher

    async def _dispatch_loop(self) -> None:
        """Single dispatcher coroutine. Drains queues by priority order."""
        try:
            while not self._stop_event.is_set():
                job = self._pop_next_job()
                if job is None:
                    # All queues empty — sleep briefly, then re-check.
                    try:
                        await asyncio.wait_for(
                            self._stop_event.wait(), timeout=_DISPATCHER_IDLE_POLL
                        )
                    except asyncio.TimeoutError:
                        pass
                    continue

                if job.status != "queued":
                    # Superseded or already-failed — skip.
                    continue

                # Acquire the global semaphore. ``acquire()`` is await-able and
                # respects cancellation, so shutdown wakes us up.
                acquired = False
                try:
                    await self._sem.acquire()
                    acquired = True
                except asyncio.CancelledError:
                    # We're being shut down. Mark the job back to queued and bail.
                    job.status = "queued"
                    raise

                if self._stop_event.is_set():
                    if acquired:
                        self._sem.release()
                    job.status = "queued"
                    break

                # Spawn the orchestrator. The wrapper releases the semaphore
                # and frees the per-user slot when the job ends.
                t = asyncio.create_task(self._run_job(job))
                self._inflight_tasks.add(t)
                t.add_done_callback(self._inflight_tasks.discard)
        except asyncio.CancelledError:
            logger.info("agent dispatcher cancelled")
            raise
        except Exception:  # pragma: no cover - defensive
            logger.exception("agent dispatcher crashed")
        finally:
            logger.info("agent dispatcher exiting")

    def _pop_next_job(self) -> Optional[AgentJob]:
        """Pop the highest-priority queued job. Returns None if all empty."""
        for name in self._drain_order:
            q = self._queues[name]
            try:
                _, _, job = q.get_nowait()
            except asyncio.QueueEmpty:
                continue
            return job
        return None

    async def _run_job(self, job: AgentJob) -> None:
        """Run the orchestrator for one job, releasing the semaphore at the end."""
        try:
            # Lazy import: the orchestrator may import sub-agents that aren't
            # available in some test paths. Doing it here keeps the registry
            # itself import-clean.
            from services.agent import orchestrator  # noqa: WPS433
            try:
                await orchestrator.run(self, job)
            except asyncio.CancelledError:
                job.status = "failed"
                job.error = "cancelled"
                logger.info("agent job cancelled: job=%s", job.job_id)
                raise
            except Exception as exc:  # pragma: no cover - orchestrator is meant to catch
                logger.exception("orchestrator crashed for job=%s: %s", job.job_id, exc)
                job.status = "failed"
                job.error = str(exc)
                self.broadcast(
                    job.user_id,
                    {
                        "type": "failed",
                        "user_id": job.user_id,
                        "plan_date": job.plan_date,
                        "data": {"error": str(exc)},
                    },
                )
                # Best-effort DB sync.
                try:
                    async with get_db() as db:
                        await db.execute(
                            "UPDATE agent_daily_runs SET status='failed', error=? "
                            "WHERE id=?",
                            (str(exc)[:500], job.run_id),
                        )
                        await db.commit()
                except Exception:
                    logger.exception("failed to persist job-failure for %s", job.job_id)
        finally:
            job.finished_at = time.time()
            # Free per-user slot once the job is terminal so a follow-up
            # enqueue (e.g. plan_change) can run.
            self._user_inflight.pop((job.user_id, job.plan_date), None)
            try:
                self._sem.release()
            except ValueError:  # pragma: no cover - semaphore over-release
                logger.warning("semaphore over-release for job=%s", job.job_id)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _today_shanghai_iso() -> str:
    """Today's date in Asia/Shanghai. Local helper to avoid pulling tasks.py."""
    from datetime import datetime, timedelta, timezone

    try:
        from zoneinfo import ZoneInfo  # type: ignore

        tz = ZoneInfo("Asia/Shanghai")
    except Exception:  # pragma: no cover - tzdata missing
        tz = timezone(timedelta(hours=8))
    return datetime.now(tz).date().isoformat()


__all__ = ["AgentJobRegistry", "GLOBAL_CONCURRENCY"]
