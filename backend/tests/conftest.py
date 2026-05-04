"""Shared pytest fixtures for the Agent V3 test suite.

Each test gets its own throw-away SQLite file in a tmp dir. ``database``
caches its ``DB_PATH`` at module import time, so we monkey-patch the
attribute on the ``database`` module for the duration of the test.

We avoid pytest-asyncio plugin fixtures because the installed combo
(pytest 9 + pytest-asyncio 0.23.5) is incompatible — instead we expose a
small ``run_async`` helper plus a sync ``initialized_db`` fixture that
runs ``init_db()`` via ``asyncio.run``.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Any, Callable, Coroutine

import pytest

# Make the backend root importable regardless of where pytest is invoked.
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def _patch_db_path(new_path: str) -> None:
    """Re-point ``database.DB_PATH`` to ``new_path`` everywhere it matters."""
    import database as _database  # noqa: WPS433
    _database.DB_PATH = new_path
    base = os.path.dirname(new_path)
    _database.AUDIO_DIR = os.path.join(base, "audio")
    _database.AVATAR_DIR = os.path.join(base, "avatars")
    os.makedirs(_database.AUDIO_DIR, exist_ok=True)
    os.makedirs(_database.AVATAR_DIR, exist_ok=True)


@pytest.fixture
def tmp_db(tmp_path):
    """Provision a fresh empty SQLite at ``tmp_path/vocab.db`` and patch it in."""
    db_file = tmp_path / "vocab.db"
    os.makedirs(tmp_path, exist_ok=True)
    _patch_db_path(str(db_file))
    _reset_module_caches()
    yield str(db_file)


def _reset_module_caches() -> None:
    """Drop in-memory caches that outlive a single test.

    Several agent modules keep TTL caches keyed by user_id / settings key.
    Tests reuse user_id=1 across throw-away DBs, so without this reset a
    later test would see a snapshot computed against the previous DB.
    """
    try:
        from services.agent import events_aggregator as _ea
        asyncio.run(_ea._PROFILE_CACHE.clear())
    except Exception:
        pass
    try:
        from services.agent import picker_review as _pr
        asyncio.run(_pr._WEIGHTS_CACHE.clear())
    except Exception:
        pass


@pytest.fixture
def initialized_db(tmp_db):
    """Run ``init_db()`` against the patched temp DB and hand back the path."""
    from database import init_db
    asyncio.run(init_db())
    return tmp_db


def run_async(coro: Coroutine[Any, Any, Any]) -> Any:
    """Run ``coro`` to completion on a fresh event loop. Used in tests."""
    return asyncio.run(coro)
