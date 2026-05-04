"""Agent V3 cron scheduler.

A single long-running ``asyncio.Task`` ticks at the three Asia/Shanghai-local
times mandated by spec §11:

* **00:30** — Iterate every active user with a study plan; enqueue
  ``priority='cron'`` jobs for today.
* **03:30** — Retry pass: re-enqueue any rows still in
  ``status IN ('failed','queued')`` for today.
* **04:00** — Atomic switch: ``UPDATE agent_daily_runs SET status='expired'``
  for every plan_date < today that hasn't already moved to
  ``complete``/``expired``. The 5-minute "yesterday article still readable"
  grace mentioned in spec §11 is enforced by the route worker (HTTP 410
  response) using the run's ``complete_at`` timestamp — we just expire the
  run row at this tick.

Implementation notes:

* The clock is Asia/Shanghai (``ZoneInfo("Asia/Shanghai")`` with a UTC+8
  fallback when ``tzdata`` is missing — same idiom as
  :mod:`services.tasks`).
* We sleep until the next tick using ``asyncio.wait_for(stop_event.wait(),
  delay)`` so a graceful shutdown wakes us up immediately.
* Tick fan-out is async-safe: each user enqueue uses
  ``AgentJobRegistry.enqueue`` which already dedupes per ``(user_id,
  plan_date)``.
* 自动跳过 14 日内零事件的僵尸用户以节约 LLM/TTS 预算。
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time as _dt_time, timedelta
from typing import Optional

from database import get_db
from services.agent.utils import SHANGHAI_TZ, shanghai_now, today_shanghai_iso

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Time helpers (Asia/Shanghai)
# ---------------------------------------------------------------------------

# Module-level aliases so tests can monkey-patch ``_shanghai_now`` to freeze
# the clock without reaching into ``services.agent.utils``.
_SHANGHAI_TZ = SHANGHAI_TZ
_shanghai_now = shanghai_now


def _today_iso() -> str:
    return _shanghai_now().date().isoformat()


# Tick definitions: (label, hour, minute)
_TICKS: tuple[tuple[str, int, int], ...] = (
    ("cron_dispatch", 0, 30),
    ("monthly_archive", 3, 0),
    ("cron_retry", 3, 30),
    ("cron_expire", 4, 0),
)

# Maximum slack we'll allow when computing "did this tick already happen
# today"? Used so that a process restart at 00:35 still picks up the 00:30
# slot rather than waiting until tomorrow.
_TICK_GRACE = timedelta(minutes=15)

# Number of minute-buckets to spread the cron_dispatch fan-out across, and
# the gap between buckets in seconds. ``_BUCKETS = 60`` + ``_BUCKET_INTERVAL
# = 60`` means dispatch runs from 00:30 → 01:29, with users where
# ``user_id % 60 == N`` enqueued at minute N. Tests monkey-patch
# ``_BUCKET_INTERVAL_SECONDS`` down to keep wall-clock under a second.
_BUCKETS = 60
_BUCKET_INTERVAL_SECONDS = 60


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def start_scheduler(app) -> asyncio.Task:
    """Spawn ``run_scheduler(app)`` as a background task.

    Sets up ``app.state.agent_scheduler_stop`` (an :class:`asyncio.Event`)
    and ``app.state.agent_scheduler_task``. Idempotent — calling twice
    returns the existing task.
    """
    existing = getattr(app.state, "agent_scheduler_task", None)
    if existing is not None and not existing.done():
        return existing
    app.state.agent_scheduler_stop = asyncio.Event()
    task = asyncio.create_task(run_scheduler(app))
    app.state.agent_scheduler_task = task
    logger.info("agent scheduler started")
    return task


async def stop_scheduler(app) -> None:
    """Signal the scheduler to stop and await its exit."""
    stop_event: Optional[asyncio.Event] = getattr(
        app.state, "agent_scheduler_stop", None
    )
    if stop_event is not None:
        stop_event.set()
    task: Optional[asyncio.Task] = getattr(
        app.state, "agent_scheduler_task", None
    )
    if task is not None and not task.done():
        try:
            await asyncio.wait_for(task, timeout=5.0)
        except asyncio.TimeoutError:
            logger.warning("agent scheduler did not stop in 5s; cancelling")
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
    app.state.agent_scheduler_task = None
    logger.info("agent scheduler stopped")


# ---------------------------------------------------------------------------
# Loop
# ---------------------------------------------------------------------------

async def run_scheduler(app) -> None:
    """Long-running loop. Stops when ``app.state.agent_scheduler_stop`` is set."""
    stop_event: asyncio.Event = getattr(
        app.state, "agent_scheduler_stop", None
    ) or asyncio.Event()
    app.state.agent_scheduler_stop = stop_event

    # Track the last (date, label) we fired so we don't double-fire after a
    # short sleep returns slightly early.
    last_fired: dict[str, str] = {}

    try:
        while not stop_event.is_set():
            now = _shanghai_now()
            label, fire_at = _next_tick_after(now)
            delay = max(0.0, (fire_at - now).total_seconds())
            logger.debug(
                "agent scheduler sleep until %s (%s) — %.1fs",
                fire_at.isoformat(),
                label,
                delay,
            )
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=delay)
                break  # stop_event fired
            except asyncio.TimeoutError:
                pass

            if stop_event.is_set():
                break

            # Confirm the wall clock is at-or-after the target tick (sleep
            # may return slightly early).
            now = _shanghai_now()
            if now < fire_at - timedelta(seconds=1):
                # Spurious wake — round-trip the loop.
                continue

            tick_key = f"{now.date().isoformat()}:{label}"
            if last_fired.get("key") == tick_key:
                continue
            last_fired["key"] = tick_key

            try:
                await _run_tick(app, label)
            except asyncio.CancelledError:
                raise
            except Exception:  # pragma: no cover - tick errors must not exit loop
                logger.exception("agent scheduler tick %s crashed", label)
    except asyncio.CancelledError:
        logger.info("agent scheduler cancelled")
        raise
    except Exception:  # pragma: no cover - defensive
        logger.exception("agent scheduler crashed")
    finally:
        logger.info("agent scheduler exiting")


# ---------------------------------------------------------------------------
# Tick handlers
# ---------------------------------------------------------------------------

async def _run_tick(app, label: str) -> None:
    if label == "cron_dispatch":
        await _tick_cron_dispatch(app)
    elif label == "cron_retry":
        await _tick_cron_retry(app)
    elif label == "cron_expire":
        await _tick_cron_expire(app)
    elif label == "monthly_archive":
        await _tick_monthly_archive(app)
    else:  # pragma: no cover
        logger.warning("agent scheduler unknown tick label=%s", label)


async def _tick_cron_dispatch(app) -> None:
    """00:30 → 01:29 — peak-shaved fan-out across ``user_id % 60`` buckets.

    Without bucketing every active user gets enqueued in the same second,
    which slams the LLM provider when DAU climbs past a few hundred. We
    instead trickle the work over an hour: bucket ``N`` (users where
    ``user_id % 60 == N``) is enqueued at minute ``00:30 + N``. The
    registry's ``asyncio.Semaphore(5)`` already paces concurrency once
    jobs are queued — bucketing prevents the queue itself from spiking.

    The loop is stop-event aware: a graceful shutdown breaks out of the
    sleep between buckets within milliseconds.
    """
    registry = getattr(app.state, "agent_jobs", None)
    if registry is None:
        logger.warning("agent scheduler: no agent_jobs registry; skipping dispatch")
        return
    today = _today_iso()
    stop_event: Optional[asyncio.Event] = getattr(
        app.state, "agent_scheduler_stop", None
    )

    total_enqueued = 0
    for bucket in range(_BUCKETS):
        if stop_event is not None and stop_event.is_set():
            logger.info(
                "agent scheduler 00:30 dispatch interrupted at bucket=%d", bucket
            )
            break
        user_ids = await _active_plan_users_in_bucket(bucket)
        if user_ids:
            logger.info(
                "agent scheduler 00:30 dispatch bucket=%d users=%d",
                bucket,
                len(user_ids),
            )
        for uid in user_ids:
            try:
                await registry.enqueue(
                    user_id=uid,
                    plan_date=today,
                    priority="cron",
                    reason=f"cron_00_30_b{bucket:02d}",
                )
                total_enqueued += 1
            except Exception:  # pragma: no cover
                logger.exception(
                    "agent scheduler enqueue failed user=%s bucket=%d",
                    uid,
                    bucket,
                )
        if bucket < _BUCKETS - 1:
            if stop_event is not None:
                try:
                    await asyncio.wait_for(
                        stop_event.wait(),
                        timeout=_BUCKET_INTERVAL_SECONDS,
                    )
                    # Stop event fired — exit the dispatch loop.
                    logger.info(
                        "agent scheduler 00:30 dispatch stopping after bucket=%d",
                        bucket,
                    )
                    break
                except asyncio.TimeoutError:
                    pass
            else:
                await asyncio.sleep(_BUCKET_INTERVAL_SECONDS)
    logger.info(
        "agent scheduler 00:30 dispatch enqueued=%d (across %d buckets)",
        total_enqueued,
        _BUCKETS,
    )


async def _tick_cron_retry(app) -> None:
    """03:30 — retry any failed/queued rows for today."""
    registry = getattr(app.state, "agent_jobs", None)
    if registry is None:
        logger.warning("agent scheduler: no agent_jobs registry; skipping retry")
        return
    today = _today_iso()
    rows: list[dict] = []
    try:
        async with get_db() as db:
            async with db.execute(
                "SELECT user_id FROM agent_daily_runs "
                "WHERE plan_date = ? AND status IN ('failed','queued')",
                (today,),
            ) as cur:
                fetched = await cur.fetchall()
        rows = [dict(r) for r in fetched]
    except Exception:  # pragma: no cover
        logger.exception("agent scheduler retry: failed to read agent_daily_runs")
        return
    logger.info("agent scheduler 03:30 retry — %d candidate rows", len(rows))
    requeued = 0
    for row in rows:
        try:
            await registry.enqueue(
                user_id=int(row["user_id"]),
                plan_date=today,
                priority="cron",
                reason="cron_03_30_retry",
            )
            requeued += 1
        except Exception:  # pragma: no cover
            logger.exception(
                "agent scheduler retry enqueue failed user=%s",
                row.get("user_id"),
            )
    logger.info("agent scheduler 03:30 retry requeued=%d", requeued)


async def _tick_cron_expire(app) -> None:
    """04:00 — flip yesterday's run rows to ``status='expired'``.

    The 5-minute access grace from spec §11 is enforced by the read route
    via ``daily_agent_articles.complete_at`` (route worker handles the
    410-Gone response). Here we just bulk-update the run rows.
    """
    today = _today_iso()
    try:
        async with get_db() as db:
            cursor = await db.execute(
                "UPDATE agent_daily_runs SET status='expired' "
                "WHERE plan_date < ? "
                "  AND status NOT IN ('expired','complete')",
                (today,),
            )
            await db.commit()
            logger.info(
                "agent scheduler 04:00 expire flipped %d row(s) plan_date<%s",
                cursor.rowcount or 0,
                today,
            )
    except Exception:  # pragma: no cover
        logger.exception("agent scheduler expire: UPDATE failed")


async def _tick_monthly_archive(app) -> None:
    """monthly_archive (fires daily at 03:00) — monthly archival of stale ``user_study_events`` rows.

    No-ops on every day except the 1st of the month, so the actual move
    runs roughly 12 times per year. The archiver itself is idempotent —
    if a previous run only partially completed, the next monthly tick
    picks up whatever is still over the cutoff.
    """
    if _shanghai_now().day != 1:
        return
    from services.agent.archiver import archive_old_events

    try:
        moved = await archive_old_events(days=90)
        logger.info(
            "agent scheduler monthly archive moved %d event row(s)", moved
        )
    except Exception:  # pragma: no cover
        logger.exception("agent scheduler archive: archive_old_events failed")


# ---------------------------------------------------------------------------
# Active-plan user enumerator
# ---------------------------------------------------------------------------

async def _active_plan_users() -> list[int]:
    """Return distinct user_ids that currently have an active study plan.

    Excludes soft-deleted users (``users.deleted_at IS NOT NULL``).
    自动跳过 14 日内零事件的僵尸用户以节约 LLM/TTS 预算。
    """
    out: list[int] = []
    try:
        async with get_db() as db:
            async with db.execute(
                "SELECT DISTINCT p.user_id FROM user_study_plans p "
                "JOIN users u ON u.id = p.user_id "
                "WHERE p.is_active = 1 AND u.deleted_at IS NULL "
                "  AND EXISTS ( "
                "    SELECT 1 FROM user_study_events e "
                "    WHERE e.user_id = p.user_id "
                "      AND e.created_at > datetime('now', '-14 days') "
                "  )"
            ) as cur:
                rows = await cur.fetchall()
        out = [int(r["user_id"]) for r in rows]
    except Exception:  # pragma: no cover - defensive
        logger.exception("agent scheduler: SELECT active users failed")
    return out


async def _active_plan_users_in_bucket(bucket: int) -> list[int]:
    """Same as :func:`_active_plan_users` but filtered by ``user_id % 60 == bucket``.

    Used by the bucketed cron_dispatch tick — at minute ``N`` of the
    dispatch hour we enqueue only the users whose id falls into bucket
    ``N``. SQLite supports ``%`` as the modulo operator inside a WHERE
    clause, so the filtering happens server-side and we never load the
    full active-plan set into memory.
    自动跳过 14 日内零事件的僵尸用户以节约 LLM/TTS 预算。
    """
    if not (0 <= bucket < _BUCKETS):
        return []
    out: list[int] = []
    try:
        async with get_db() as db:
            async with db.execute(
                "SELECT DISTINCT p.user_id FROM user_study_plans p "
                "JOIN users u ON u.id = p.user_id "
                "WHERE p.is_active = 1 AND u.deleted_at IS NULL "
                "  AND (p.user_id % ?) = ? "
                "  AND EXISTS ( "
                "    SELECT 1 FROM user_study_events e "
                "    WHERE e.user_id = p.user_id "
                "      AND e.created_at > datetime('now', '-14 days') "
                "  )",
                (_BUCKETS, bucket),
            ) as cur:
                rows = await cur.fetchall()
        out = [int(r["user_id"]) for r in rows]
    except Exception:  # pragma: no cover - defensive
        logger.exception(
            "agent scheduler: SELECT bucket=%d users failed", bucket
        )
    return out


# ---------------------------------------------------------------------------
# Tick clock
# ---------------------------------------------------------------------------

def _next_tick_after(now: datetime) -> tuple[str, datetime]:
    """Return (label, datetime) for the next tick strictly after ``now``.

    If the tick was supposed to fire within ``_TICK_GRACE`` of ``now`` (e.g.
    the process started 5 minutes after 00:30) we still fire it — the run
    row UNIQUE constraint dedupes redundant enqueues.
    """
    today = now.date()
    candidates: list[tuple[str, datetime]] = []
    for label, hh, mm in _TICKS:
        when = datetime.combine(
            today, _dt_time(hour=hh, minute=mm), tzinfo=_SHANGHAI_TZ
        )
        if when <= now - _TICK_GRACE:
            # Slot already passed today; schedule for tomorrow.
            when = when + timedelta(days=1)
        candidates.append((label, when))
    candidates.sort(key=lambda x: x[1])
    return candidates[0]


__all__ = [
    "run_scheduler",
    "start_scheduler",
    "stop_scheduler",
]
