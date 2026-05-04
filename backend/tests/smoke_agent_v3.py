"""Smoke test runner — talks to the live backend on port 8001.

Bypasses the email-verification register flow by inserting a user directly
into the prod DB and minting a JWT via :func:`services.auth.create_access_token`.
Then exercises the agent V3 hot path:

    1. GET  /api/study/today/state    (creates run row + 401-gated check)
    2. POST /api/study/today/prepare  (enqueues instant job)
    3. Poll GET /today/state until words_ready or timeout
    4. GET  /api/study/today/words
    5. GET  /api/study/today/article  (degrade path expected if no LLM)

Prints exact HTTP status + JSON body for each step.
"""
from __future__ import annotations

import asyncio
import json
import secrets
import sys
import time
from pathlib import Path

import aiosqlite
import httpx

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from database import DB_PATH  # noqa: E402  — must follow path tweak
from services.auth import create_access_token  # noqa: E402

BASE = "http://127.0.0.1:8001"


async def make_test_user() -> tuple[int, str]:
    suffix = secrets.token_hex(4)
    username = f"smoke_{suffix}"
    email = f"smoke_{suffix}@example.com"
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            """
            INSERT INTO users (username, email, password_hash, avatar)
            VALUES (?, ?, 'x', '🐱')
            """,
            (username, email),
        )
        await db.commit()
        user_id = cur.lastrowid
        async with db.execute(
            "SELECT id, token_version FROM users WHERE id=?", (user_id,)
        ) as cur2:
            row = await cur2.fetchone()
    token = create_access_token(
        subject=int(row[0]), audience="user",
        token_version=int(row[1] or 0),
    )
    return user_id, token


def _hdr(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _show(label: str, resp: httpx.Response) -> dict:
    body: object
    try:
        body = resp.json()
    except Exception:
        body = resp.text
    print(f"\n=== {label} ===")
    print(f"HTTP {resp.status_code}")
    print(json.dumps(body, ensure_ascii=False, indent=2)[:2000])
    return body if isinstance(body, dict) else {}


async def main() -> int:
    user_id, token = await make_test_user()
    print(f"Created user_id={user_id}")
    print(f"Token={token[:32]}…")
    headers = _hdr(token)

    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as client:
        # 1. Pre-prepare state — should 200, with no run row yet.
        r = await client.get("/api/study/today/state", headers=headers)
        _show("GET /today/state (initial)", r)
        if r.status_code != 200:
            print("FATAL: state endpoint not 200")
            return 2

        # 2. Trigger cold-start instant job.
        r = await client.post("/api/study/today/prepare", headers=headers)
        _show("POST /today/prepare", r)
        if r.status_code not in (200, 201, 202):
            print("FATAL: prepare endpoint not 2xx")
            return 2

        # 3. Poll state until words_ready or timeout.
        deadline = time.time() + 60.0
        words_ready = False
        last_state = {}
        while time.time() < deadline:
            r = await client.get("/api/study/today/state", headers=headers)
            if r.status_code == 200:
                last_state = r.json()
                if last_state.get("words_ready") or last_state.get("status") in (
                    "complete", "failed", "words_ready", "article_ready"
                ):
                    words_ready = bool(last_state.get("words_ready"))
                    break
            await asyncio.sleep(1.0)
        print("\n=== Poll result ===")
        print(json.dumps(last_state, ensure_ascii=False, indent=2)[:2000])
        print(f"words_ready={words_ready} elapsed={time.time() - (deadline - 60.0):.1f}s")

        # 4. /today/words
        r = await client.get("/api/study/today/words", headers=headers)
        _show("GET /today/words", r)

        # 5. /today/article — expected to degrade (no LLM in dev) or 404.
        r = await client.get("/api/study/today/article", headers=headers)
        _show("GET /today/article", r)
        if r.status_code == 500:
            print("FATAL: article endpoint 500'd — should degrade, not crash")
            return 3

    print("\nSmoke OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
