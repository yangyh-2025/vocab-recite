"""Shared utilities for the agent pipeline.

Single source of truth for:

* Asia/Shanghai timezone-aware ``now`` / ``today`` helpers.
* A small async-safe TTL cache primitive used by the ProfileSnapshot
  cache and the Phase-3 weight settings cache.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Generic, Optional, TypeVar

try:
    from zoneinfo import ZoneInfo  # type: ignore

    SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # pragma: no cover
    SHANGHAI_TZ = timezone(timedelta(hours=8))


def shanghai_now() -> datetime:
    return datetime.now(SHANGHAI_TZ)


# Backwards-compat alias — some modules import ``now_shanghai`` instead.
def now_shanghai() -> datetime:
    return shanghai_now()


def today_shanghai_iso() -> str:
    return shanghai_now().date().isoformat()


T = TypeVar("T")


class TTLCache(Generic[T]):
    """Tiny async-safe TTL cache.

    Keys are arbitrary hashables. Values expire after ``ttl_seconds``.
    Designed for low-cardinality caches (per-user snapshots, settings
    table reads) — not a general LRU.
    """

    def __init__(self, ttl_seconds: float, max_size: int = 1024) -> None:
        self._ttl = float(ttl_seconds)
        self._max_size = int(max_size)
        self._data: dict[Any, tuple[float, T]] = {}
        self._lock = asyncio.Lock()

    async def get(self, key: Any) -> Optional[T]:
        async with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            ts, value = entry
            if time.monotonic() - ts > self._ttl:
                self._data.pop(key, None)
                return None
            return value

    async def set(self, key: Any, value: T) -> None:
        async with self._lock:
            if len(self._data) >= self._max_size:
                # Evict the oldest entry (LRU-ish; cheap O(n)).
                oldest = min(self._data.items(), key=lambda kv: kv[1][0])[0]
                self._data.pop(oldest, None)
            self._data[key] = (time.monotonic(), value)

    async def invalidate(self, key: Any) -> None:
        async with self._lock:
            self._data.pop(key, None)

    async def clear(self) -> None:
        async with self._lock:
            self._data.clear()


__all__ = [
    "SHANGHAI_TZ",
    "shanghai_now",
    "now_shanghai",
    "today_shanghai_iso",
    "TTLCache",
]
