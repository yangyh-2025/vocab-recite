"""EventAggregator sub-agent.

Reads ``user_study_events``, ``user_study_cards``, ``user_study_sessions``
and ``users`` and folds them into a :class:`ProfileSnapshot` consumed by the
downstream sub-agents (Picker / Promoter / Profiler / Author).

Cold-start safe: a user with zero events / zero cards still gets a usable
snapshot populated with safe defaults.
"""

from __future__ import annotations

import json
import logging
import statistics
from datetime import datetime, timedelta, timezone
from typing import Optional

from database import get_db
from services.agent.types import ProfileSnapshot
from services.agent.utils import (
    SHANGHAI_TZ as _SHANGHAI_TZ,
    TTLCache,
    shanghai_now as _now_shanghai,
)

logger = logging.getLogger(__name__)

# In-memory ProfileSnapshot cache. The aggregate runs ~10 SQL queries against
# user_study_events / user_study_cards / users / agent_daily_runs — for back-
# to-back orchestrator runs (e.g. during dashboard polling or rapid plan-change
# triggers) this is wasteful since the underlying signals barely move minute
# to minute. A 5-minute TTL keeps the data fresh enough while collapsing the
# common "two runs in a row" case into a single query batch. Callers that
# need fresh data (e.g. ``priority='instant'`` or ``'plan_change'``) pass
# ``bypass_cache=True`` to skip the cache.
_PROFILE_CACHE: TTLCache[ProfileSnapshot] = TTLCache(ttl_seconds=300.0, max_size=512)


async def invalidate_cache(user_id: int) -> None:
    """Drop the cached ProfileSnapshot for ``user_id`` (best-effort)."""
    try:
        await _PROFILE_CACHE.invalidate(int(user_id))
    except Exception:  # pragma: no cover - defence
        pass


def _cutoff_iso(days: int) -> str:
    """ISO timestamp ``days`` ago in Asia/Shanghai (naive ``YYYY-MM-DD HH:MM:SS``).

    SQLite ``CURRENT_TIMESTAMP`` is naive UTC, so we compare to a naive UTC
    value rather than a tz-aware one.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    return cutoff.strftime("%Y-%m-%d %H:%M:%S")


def _percentile(values: list[float], pct: float) -> Optional[float]:
    if not values:
        return None
    if len(values) == 1:
        return float(values[0])
    sorted_vals = sorted(values)
    k = (len(sorted_vals) - 1) * pct
    lower = int(k)
    upper = min(lower + 1, len(sorted_vals) - 1)
    frac = k - lower
    return float(sorted_vals[lower]) * (1 - frac) + float(sorted_vals[upper]) * frac


async def _column_exists(db, table: str, column: str) -> bool:
    async with db.execute(f"PRAGMA table_info({table})") as cursor:
        rows = await cursor.fetchall()
    return any(row["name"] == column for row in rows)


async def aggregate(user_id: int, days: int = 14, *, bypass_cache: bool = False) -> ProfileSnapshot:
    """Return a :class:`ProfileSnapshot` for ``user_id`` over the last ``days``.

    Cached for 5 minutes per user. Pass ``bypass_cache=True`` to force a fresh
    aggregation — used by ``priority='instant'`` / ``'plan_change'`` runs where
    a stale snapshot would defeat the point of the trigger.
    """
    if not bypass_cache:
        cached = await _PROFILE_CACHE.get(int(user_id))
        if cached is not None:
            return cached
    cutoff = _cutoff_iso(days)
    snapshot = ProfileSnapshot(user_id=user_id)

    async with get_db() as db:
        # rating_hist (rate_0/rate_1/rate_2)
        rating_hist: dict = {0: 0, 1: 0, 2: 0}
        async with db.execute(
            """
            SELECT event_type, COUNT(*) AS c
            FROM user_study_events
            WHERE user_id = ? AND created_at >= ?
              AND event_type IN ('rate_0','rate_1','rate_2')
            GROUP BY event_type
            """,
            (user_id, cutoff),
        ) as cur:
            for row in await cur.fetchall():
                try:
                    bucket = int(row["event_type"].split("_", 1)[1])
                except (ValueError, IndexError):
                    continue
                rating_hist[bucket] = int(row["c"] or 0)
        snapshot.rating_hist = rating_hist

        # response_ms stats
        async with db.execute(
            """
            SELECT response_ms FROM user_study_events
            WHERE user_id = ? AND created_at >= ? AND response_ms IS NOT NULL
            """,
            (user_id, cutoff),
        ) as cur:
            response_rows = await cur.fetchall()
        rms = [int(r["response_ms"]) for r in response_rows if r["response_ms"] is not None]
        if rms:
            snapshot.response_ms_avg = float(statistics.fmean(rms))
            snapshot.response_ms_p50 = _percentile(rms, 0.50)
            snapshot.response_ms_p90 = _percentile(rms, 0.90)

        # lapses_top_words — top 20 by lapses DESC
        async with db.execute(
            """
            SELECT word FROM user_study_cards
            WHERE user_id = ? AND lapses > 0
            ORDER BY lapses DESC, last_reviewed_at DESC
            LIMIT 20
            """,
            (user_id,),
        ) as cur:
            snapshot.lapses_top_words = [row["word"] for row in await cur.fetchall()]

        # recent_skip_rate / recent_delete_rate
        async with db.execute(
            """
            SELECT event_type, COUNT(*) AS c
            FROM user_study_events
            WHERE user_id = ? AND created_at >= ?
            GROUP BY event_type
            """,
            (user_id, cutoff),
        ) as cur:
            type_counts = {row["event_type"]: int(row["c"] or 0) for row in await cur.fetchall()}

        flips = type_counts.get("flip", 0)
        skips = type_counts.get("skip", 0)
        deletes = type_counts.get("delete", 0)
        flip_or_skip = flips + skips
        if flip_or_skip > 0:
            snapshot.recent_skip_rate = skips / flip_or_skip
        total_events = sum(type_counts.values())
        if total_events > 0:
            snapshot.recent_delete_rate = deletes / total_events

        # last_session_date / sessions_last_14d
        cutoff_date = (_now_shanghai().date() - timedelta(days=days)).isoformat()
        async with db.execute(
            """
            SELECT MAX(session_date) AS last_d, COUNT(*) AS c
            FROM user_study_sessions
            WHERE user_id = ? AND session_date >= ?
            """,
            (user_id, cutoff_date),
        ) as cur:
            row = await cur.fetchone()
            if row:
                snapshot.last_session_date = row["last_d"]
                snapshot.sessions_last_14d = int(row["c"] or 0)

        # users.* — prefer_level, topic_blacklist, personality_summary
        has_personality = await _column_exists(db, "users", "agent_personality_summary")
        cols = "agent_prefer_level, agent_topic_blacklist"
        if has_personality:
            cols += ", agent_personality_summary"
        async with db.execute(
            f"SELECT {cols} FROM users WHERE id = ?",
            (user_id,),
        ) as cur:
            urow = await cur.fetchone()
        if urow is not None:
            snapshot.prefer_level = urow["agent_prefer_level"] or None
            raw_blacklist = urow["agent_topic_blacklist"]
            if raw_blacklist:
                try:
                    parsed = json.loads(raw_blacklist)
                    if isinstance(parsed, list):
                        snapshot.topic_blacklist = [str(x) for x in parsed]
                except (ValueError, TypeError) as exc:
                    logger.warning(
                        "events_aggregator: bad topic_blacklist json for user=%s: %s",
                        user_id,
                        exc,
                    )
                    snapshot.topic_blacklist = []
            if has_personality:
                snapshot.personality_summary = urow["agent_personality_summary"] or None

        # days_since_last_complete — days since the user's most recent
        # successful agent_daily_runs row. 999 sentinel when never.
        try:
            async with db.execute(
                "SELECT MAX(complete_at) AS last_complete FROM agent_daily_runs "
                "WHERE user_id = ? AND status = 'complete'",
                (user_id,),
            ) as cur:
                lc_row = await cur.fetchone()
            last_complete = lc_row["last_complete"] if lc_row else None
        except Exception as exc:
            logger.warning(
                "events_aggregator: last_complete query failed user=%s: %s",
                user_id,
                exc,
            )
            last_complete = None

        if last_complete:
            try:
                ts_str = str(last_complete)
                if ts_str.endswith("Z"):
                    ts_str = ts_str[:-1] + "+00:00"
                ts = datetime.fromisoformat(ts_str)
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                delta = datetime.now(timezone.utc) - ts
                snapshot.days_since_last_complete = max(0, delta.days)
            except Exception as exc:
                logger.warning(
                    "events_aggregator: bad last_complete ts=%r user=%s: %s",
                    last_complete,
                    user_id,
                    exc,
                )
                snapshot.days_since_last_complete = 999
        else:
            snapshot.days_since_last_complete = 999

        # is_pro = member_until in the future (matches guards/budget._user_is_pro)
        is_pro = False
        try:
            async with db.execute(
                "SELECT member_until FROM users WHERE id = ?",
                (user_id,),
            ) as cur:
                mu_row = await cur.fetchone()
            if mu_row and mu_row["member_until"]:
                mu_str = str(mu_row["member_until"])
                if mu_str.endswith("Z"):
                    mu_str = mu_str[:-1] + "+00:00"
                mu_ts = datetime.fromisoformat(mu_str)
                if mu_ts.tzinfo is None:
                    mu_ts = mu_ts.replace(tzinfo=timezone.utc)
                is_pro = mu_ts > datetime.now(timezone.utc)
        except Exception as exc:
            logger.warning(
                "events_aggregator: is_pro check failed user=%s: %s", user_id, exc
            )

        # active_days_in_14 = distinct study-event dates in the last 14 days
        active_days_in_14 = 0
        try:
            async with db.execute(
                """
                SELECT COUNT(DISTINCT DATE(created_at)) AS d
                FROM user_study_events
                WHERE user_id = ? AND created_at >= ?
                """,
                (user_id, _cutoff_iso(14)),
            ) as cur:
                ad_row = await cur.fetchone()
            if ad_row:
                active_days_in_14 = int(ad_row["d"] or 0)
        except Exception as exc:
            logger.warning(
                "events_aggregator: active_days query failed user=%s: %s",
                user_id,
                exc,
            )

        snapshot.extras["phase3_enabled"] = bool(is_pro or active_days_in_14 >= 7)

        # 最近 30 天点踩主题临时降权
        try:
            async with db.execute(
                """
                SELECT theme, title FROM daily_agent_articles
                WHERE user_id = ? AND thumb_up = 0 AND created_at >= ?
                ORDER BY created_at DESC LIMIT 20
                """,
                (user_id, _cutoff_iso(30)),
            ) as cur:
                td_rows = await cur.fetchall()
            disliked: list[str] = []
            for r in td_rows:
                t = (r["theme"] or "").strip() or (r["title"] or "").strip()
                if t:
                    disliked.append(t)
            if disliked:
                existing = list(snapshot.topic_blacklist or [])
                seen = {x for x in existing}
                for t in disliked:
                    if t not in seen:
                        existing.append(t)
                        seen.add(t)
                snapshot.topic_blacklist = existing
        except Exception as exc:
            logger.warning(
                "events_aggregator: thumb_down feedback failed user=%s: %s",
                user_id,
                exc,
            )

    if not bypass_cache:
        try:
            await _PROFILE_CACHE.set(int(user_id), snapshot)
        except Exception:  # pragma: no cover - defence
            pass
    return snapshot


__all__ = ["aggregate", "invalidate_cache"]
