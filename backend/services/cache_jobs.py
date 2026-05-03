"""Process-singleton background job system for cache preheat.

Replaces the previous SSE-coupled per-request streaming pattern in
`backend/routers/cache.py` and `backend/routers/admin_wordbooks.py`.

Design highlights:
    - The worker is an `asyncio.create_task` scheduled on the FastAPI event
      loop, NOT inside a `StreamingResponse` generator. Closing the browser
      stops the SSE subscriber, but the worker keeps running.
    - Cancellation is real: a per-job `asyncio.Event` plus `task.cancel()` on
      every per-word subtask currently in-flight, with cancel checks before
      every blocking `await`.
    - SSE subscribers attach/detach to the running job through queues; a
      ring buffer flushes recent events to newcomers so reconnects don't see
      "0/0/0".
    - Global single-job concurrency: `start_*` raises `JobConflictError` when
      a job is already running/stopping, surfaced as HTTP 409 by routers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from database import get_db
from services.llm import lookup_word
from services.tts import generate_tts_audio

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

BATCH_SIZE = 50
CONCURRENCY_LIMIT = 5
LLM_TIMEOUT = 45.0
TTS_TIMEOUT = 30.0
MAX_RETRIES = 3
RETRY_DELAY = 2.0
RING_BUFFER_CAP = 500
SUBSCRIBER_QUEUE_CAP = 200
FAILED_WORDS_TAIL = 200


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class CachePreheatJob:
    job_id: str
    scope: str
    scope_label: str
    total: int
    skipped: int = 0
    cached: int = 0
    failed: int = 0
    stopped: int = 0
    status: str = "running"
    failed_words: list[dict] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    error: Optional[str] = None
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    events: deque = field(default_factory=lambda: deque(maxlen=RING_BUFFER_CAP))
    subscribers: list[asyncio.Queue] = field(default_factory=list)
    task: Optional[asyncio.Task] = None
    _running_subtasks: set = field(default_factory=set)


class JobConflictError(Exception):
    """Raised when start_* is called while a job is running/stopping."""

    def __init__(self, current_job: CachePreheatJob) -> None:
        super().__init__(f"job {current_job.job_id} already running")
        self.current_job = current_job


# ---------------------------------------------------------------------------
# Cache-status helpers (private to this module)
# ---------------------------------------------------------------------------

async def _get_cache_status(db, phrase: str) -> str:
    """Return 'none', 'text_only', or 'full'."""
    async with db.execute(
        "SELECT result, audio_data FROM lookup_cache WHERE phrase = ?", (phrase,)
    ) as cursor:
        row = await cursor.fetchone()
    if not row or not row["result"]:
        return "none"
    if row["audio_data"]:
        return "full"
    return "text_only"


async def _save_full_cache(db, phrase: str, result_text: str, audio_data: bytes) -> None:
    await db.execute(
        "INSERT OR REPLACE INTO lookup_cache (phrase, result, audio_data) VALUES (?, ?, ?)",
        (phrase, result_text, audio_data),
    )
    await db.commit()


async def _save_audio_only(db, phrase: str, audio_data: bytes) -> None:
    await db.execute(
        "UPDATE lookup_cache SET audio_data = ? WHERE phrase = ?",
        (audio_data, phrase),
    )
    await db.commit()


def _is_retryable(msg: str) -> bool:
    """Only retry on timeout / network-flavoured errors."""
    if not msg:
        return False
    lower = msg.lower()
    return "超时" in msg or "timeout" in lower


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

class CacheJobRegistry:
    """Process-singleton registry of cache-preheat jobs.

    Holds at most one active job at a time. The most recently completed job
    is kept in `_last_completed` so the admin UI can show the previous run's
    summary after a refresh.
    """

    def __init__(self) -> None:
        self._job: Optional[CachePreheatJob] = None
        self._last_completed: Optional[CachePreheatJob] = None
        self._lock = asyncio.Lock()
        self._semaphore: Optional[asyncio.Semaphore] = None

    # -- public accessors --------------------------------------------------

    @property
    def current(self) -> Optional[CachePreheatJob]:
        return self._job

    @property
    def last(self) -> Optional[CachePreheatJob]:
        return self._last_completed

    # -- start / stop ------------------------------------------------------

    async def start_admin_batch(self, words: list[str]) -> CachePreheatJob:
        """Schedule the admin-batch worker. Raises JobConflictError if busy."""
        cleaned = list(
            dict.fromkeys((w or "").strip().lower() for w in words if (w or "").strip())
        )
        async with self._lock:
            self._raise_if_busy()
            job = CachePreheatJob(
                job_id=uuid.uuid4().hex,
                scope="admin-batch",
                scope_label="管理员批量预热",
                total=len(cleaned),
            )
            self._job = job
            job.task = asyncio.create_task(self._run_admin_batch(job, cleaned))
        return job

    async def start_wordbook(self, book_id: int, book_name: str) -> CachePreheatJob:
        """Schedule the wordbook worker. Raises JobConflictError if busy."""
        async with self._lock:
            self._raise_if_busy()
            job = CachePreheatJob(
                job_id=uuid.uuid4().hex,
                scope=f"wordbook-{book_id}",
                scope_label=f"《{book_name}》预热",
                total=0,  # filled in by the worker after SQL lookup
            )
            self._job = job
            job.task = asyncio.create_task(self._run_wordbook(job, book_id))
        return job

    async def stop(self) -> bool:
        """Signal the current job to stop. Returns True if a job was running.

        We set the cancel event so any in-flight subtasks see it on their
        next cancel-check, and call `.cancel()` on every per-word task that
        is currently awaiting a network call so they break out of `await`s
        with `CancelledError` rather than waiting up to 75s for timeouts.
        """
        async with self._lock:
            job = self._job
            if job is None or job.status not in {"running"}:
                return False
            job.status = "stopping"
            job.cancel_event.set()
            for t in list(job._running_subtasks):
                if not t.done():
                    t.cancel()
        # Broadcast outside the lock so subscribers see the status flip.
        self._broadcast(job, {"type": "status", "status": "stopping"})
        return True

    # -- subscribe ---------------------------------------------------------

    def subscribe(self, job: CachePreheatJob) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_CAP)
        job.subscribers.append(q)
        return q

    def unsubscribe(self, job: CachePreheatJob, q: asyncio.Queue) -> None:
        try:
            job.subscribers.remove(q)
        except ValueError:
            pass

    # -- snapshot ---------------------------------------------------------

    def snapshot(self, job: Optional[CachePreheatJob]) -> Optional[dict]:
        if job is None:
            return None
        return {
            "job_id": job.job_id,
            "scope": job.scope,
            "scope_label": job.scope_label,
            "total": job.total,
            "skipped": job.skipped,
            "cached": job.cached,
            "failed": job.failed,
            "stopped": job.stopped,
            "status": job.status,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "error": job.error,
            "failed_words": list(job.failed_words[-FAILED_WORDS_TAIL:]),
        }

    # -- internals --------------------------------------------------------

    def _raise_if_busy(self) -> None:
        if self._job is not None and self._job.status in {"running", "stopping"}:
            raise JobConflictError(self._job)

    def _broadcast(self, job: CachePreheatJob, event: dict) -> None:
        """Append to ring buffer and fanout to subscribers.

        On QueueFull we drop the oldest queued event and emit a `resync`
        marker so the client knows to re-pull /current.
        """
        job.events.append(event)
        for q in list(job.subscribers):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                # Drop oldest, then put. If still full (shouldn't be), give
                # up on this subscriber to avoid blocking the worker.
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    q.put_nowait({"type": "resync"})
                    q.put_nowait(event)
                except asyncio.QueueFull:
                    logger.warning(
                        "cache_jobs subscriber queue full after resync; dropping event"
                    )

    def _record_result(self, job: CachePreheatJob, result: dict) -> None:
        """Update counters + ring buffer for a single per-word result."""
        status = result.get("status")
        if status == "skipped":
            job.skipped += 1
        elif status == "cached":
            job.cached += 1
        elif status == "stopped":
            job.stopped += 1
        elif status == "error":
            job.failed += 1
            job.failed_words.append(
                {"phrase": result.get("phrase", ""), "message": result.get("message", "")}
            )
        self._broadcast(job, result)

    # -- workers ---------------------------------------------------------

    async def _run_admin_batch(
        self, job: CachePreheatJob, words: list[str]
    ) -> None:
        try:
            await self._classify_and_run(job, words)
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("cache preheat admin-batch crashed")
            job.status = "error"
            job.error = str(exc)
        finally:
            await self._finalize(job)

    async def _run_wordbook(self, job: CachePreheatJob, book_id: int) -> None:
        try:
            async with get_db() as db:
                async with db.execute(
                    "SELECT word FROM word_book_entries "
                    "WHERE book_id = ? ORDER BY order_index, id",
                    (book_id,),
                ) as cur:
                    rows = await cur.fetchall()
            words = [r["word"] for r in rows]
            job.total = len(words)
            await self._classify_and_run(job, words)
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("cache preheat wordbook crashed")
            job.status = "error"
            job.error = str(exc)
        finally:
            await self._finalize(job)

    async def _finalize(self, job: CachePreheatJob) -> None:
        """Common end-of-job housekeeping. Runs in `finally` so it always fires."""
        job.finished_at = time.time()
        if job.status in {"running", "stopping"}:
            job.status = "stopped" if job.cancel_event.is_set() else "completed"
        summary = {
            "total": job.total,
            "skipped": job.skipped,
            "cached": job.cached,
            "failed": job.failed,
            "stopped": job.stopped,
        }
        self._broadcast(
            job,
            {
                "done": True,
                "status": job.status,
                "summary": summary,
                "error": job.error,
            },
        )
        async with self._lock:
            self._last_completed = job
            if self._job is job:
                self._job = None

    # -- pipeline -------------------------------------------------------

    async def _classify_and_run(
        self, job: CachePreheatJob, words: list[str]
    ) -> None:
        if not words:
            return

        full_words, text_only_words, none_words = await self._classify_words(words)

        for w in full_words:
            self._record_result(job, {"phrase": w, "status": "skipped"})

        if job.cancel_event.is_set():
            return

        all_jobs = [(w, self._process_text_and_audio) for w in none_words] + [
            (w, self._process_audio_only) for w in text_only_words
        ]

        # Per-job semaphore so two consecutive jobs don't share state.
        semaphore = asyncio.Semaphore(CONCURRENCY_LIMIT)

        for i in range(0, len(all_jobs), BATCH_SIZE):
            if job.cancel_event.is_set():
                break
            batch = all_jobs[i:i + BATCH_SIZE]
            batch_num = i // BATCH_SIZE + 1
            total_batches = (len(all_jobs) + BATCH_SIZE - 1) // BATCH_SIZE
            logger.info(
                "cache preheat job=%s batch %d/%d started (%d words)",
                job.job_id, batch_num, total_batches, len(batch),
            )

            tasks = []
            for w, processor in batch:
                t = asyncio.create_task(
                    self._process_with_retry(job, w, processor, semaphore)
                )
                job._running_subtasks.add(t)
                t.add_done_callback(job._running_subtasks.discard)
                tasks.append(t)

            for completed in asyncio.as_completed(tasks):
                try:
                    result = await completed
                except asyncio.CancelledError:
                    # Subtask cancelled mid-flight (stop pressed) — count as
                    # stopped without a phrase (we don't know which one).
                    self._record_result(
                        job, {"phrase": "", "status": "stopped"}
                    )
                    continue
                self._record_result(job, result)

            logger.info(
                "cache preheat job=%s batch %d/%d done",
                job.job_id, batch_num, total_batches,
            )

    async def _classify_words(
        self, words: list[str]
    ) -> tuple[list[str], list[str], list[str]]:
        """Three-way split using the existing _get_cache_status SQL."""
        full_words: list[str] = []
        text_only_words: list[str] = []
        none_words: list[str] = []
        async with get_db() as db:
            for word in words:
                status = await _get_cache_status(db, word)
                if status == "full":
                    full_words.append(word)
                elif status == "text_only":
                    text_only_words.append(word)
                else:
                    none_words.append(word)
        return full_words, text_only_words, none_words

    # -- per-word processors -------------------------------------------

    async def _process_text_and_audio(
        self, job: CachePreheatJob, word: str, semaphore: asyncio.Semaphore
    ) -> dict:
        if job.cancel_event.is_set():
            return {"phrase": word, "status": "stopped"}
        try:
            async with semaphore:
                if job.cancel_event.is_set():
                    return {"phrase": word, "status": "stopped"}

                try:
                    result_text = await asyncio.wait_for(
                        lookup_word(word), timeout=LLM_TIMEOUT
                    )
                    json.loads(result_text)
                except asyncio.TimeoutError:
                    logger.error("cache preheat text timeout for '%s'", word)
                    return {"phrase": word, "status": "error", "message": "翻译请求超时（45秒）"}
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error("cache preheat text failed for '%s': %s", word, exc)
                    return {"phrase": word, "status": "error", "message": str(exc)}

                if job.cancel_event.is_set():
                    return {"phrase": word, "status": "stopped"}

                try:
                    audio_data = await asyncio.wait_for(
                        generate_tts_audio(word), timeout=TTS_TIMEOUT
                    )
                except asyncio.TimeoutError:
                    logger.warning("cache preheat audio timeout for '%s'", word)
                    return {"phrase": word, "status": "error", "message": "音频请求超时（30秒）"}
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("cache preheat audio failed for '%s': %s", word, exc)
                    return {
                        "phrase": word,
                        "status": "error",
                        "message": f"翻译成功但音频生成失败: {exc}",
                    }

                if job.cancel_event.is_set():
                    return {"phrase": word, "status": "stopped"}

                try:
                    async with get_db() as db:
                        await _save_full_cache(db, word, result_text, audio_data)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error("cache preheat save failed for '%s': %s", word, exc)
                    return {"phrase": word, "status": "error", "message": str(exc)}

                return {"phrase": word, "status": "cached"}
        except asyncio.CancelledError:
            return {"phrase": word, "status": "stopped"}

    async def _process_audio_only(
        self, job: CachePreheatJob, word: str, semaphore: asyncio.Semaphore
    ) -> dict:
        if job.cancel_event.is_set():
            return {"phrase": word, "status": "stopped"}
        try:
            async with semaphore:
                if job.cancel_event.is_set():
                    return {"phrase": word, "status": "stopped"}

                try:
                    audio_data = await asyncio.wait_for(
                        generate_tts_audio(word), timeout=TTS_TIMEOUT
                    )
                except asyncio.TimeoutError:
                    logger.warning("cache preheat audio timeout for '%s'", word)
                    return {"phrase": word, "status": "error", "message": "音频请求超时（30秒）"}
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("cache preheat audio failed for '%s': %s", word, exc)
                    return {"phrase": word, "status": "error", "message": str(exc)}

                if job.cancel_event.is_set():
                    return {"phrase": word, "status": "stopped"}

                try:
                    async with get_db() as db:
                        await _save_audio_only(db, word, audio_data)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error("cache preheat save audio failed for '%s': %s", word, exc)
                    return {"phrase": word, "status": "error", "message": str(exc)}

                return {"phrase": word, "status": "cached"}
        except asyncio.CancelledError:
            return {"phrase": word, "status": "stopped"}

    async def _process_with_retry(
        self,
        job: CachePreheatJob,
        word: str,
        processor,
        semaphore: asyncio.Semaphore,
    ) -> dict:
        result: dict = {"phrase": word, "status": "error", "message": "unknown"}
        for attempt in range(1, MAX_RETRIES + 2):
            if job.cancel_event.is_set():
                return {"phrase": word, "status": "stopped"}
            try:
                result = await processor(job, word, semaphore)
            except asyncio.CancelledError:
                return {"phrase": word, "status": "stopped"}
            if result["status"] != "error":
                return result
            msg = result.get("message", "")
            if _is_retryable(msg) and attempt <= MAX_RETRIES:
                logger.info(
                    "Retrying cache preheat for '%s' (attempt %d/%d)",
                    word, attempt, MAX_RETRIES + 1,
                )
                if job.cancel_event.is_set():
                    return {"phrase": word, "status": "stopped"}
                try:
                    await asyncio.sleep(RETRY_DELAY)
                except asyncio.CancelledError:
                    return {"phrase": word, "status": "stopped"}
                continue
            return result
        return result
