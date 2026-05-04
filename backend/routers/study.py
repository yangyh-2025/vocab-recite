"""User-facing 背单词 endpoints.

Routes:
    GET    /api/study/books               - list active word books
    GET    /api/study/plan                - current plan (or null) + stats
    POST   /api/study/plan                - start / restart a plan
    DELETE /api/study/plan                - abandon current plan
    GET    /api/study/queue               - today's queue (review + new)
    POST   /api/study/review              - submit rating, advance SRS
    DELETE /api/study/cards/{card_id}     - drop a word from your study set
    GET    /api/study/progress            - profile-side full progress card
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from database import get_db
from deps import get_current_user
from models import (
    CardBatchOp,
    ReviewSubmitRequest,
    ReviewSubmitResponse,
    StudyCardOut,
    StudyPlanCreate,
    StudyPlanOut,
    StudyPlanUpdate,
    StudyProgressOut,
    StudyQueueOut,
    StudySessionOut,
    StudyStatsOut,
    WordBookOut,
)
from services.srs import CardState, compute_next_state, today_iso

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/study", tags=["study"])


# ---------------------------------------------------------------------------
# Word books
# ---------------------------------------------------------------------------

@router.get("/books", response_model=List[WordBookOut])
async def list_books(_user: dict = Depends(get_current_user)) -> List[WordBookOut]:
    async with get_db() as db:
        async with db.execute(
            """
            SELECT id, name, description, cover_emoji, word_count,
                   is_active, sort_order, created_at, updated_at
            FROM word_books
            WHERE is_active = 1
            ORDER BY sort_order, id
            """
        ) as cur:
            rows = await cur.fetchall()
    return [
        WordBookOut(
            id=r["id"],
            name=r["name"],
            description=r["description"],
            cover_emoji=r["cover_emoji"] or "📘",
            word_count=r["word_count"] or 0,
            is_active=bool(r["is_active"]),
            sort_order=r["sort_order"] or 0,
            created_at=str(r["created_at"]),
            updated_at=str(r["updated_at"]) if r["updated_at"] else None,
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Plans
# ---------------------------------------------------------------------------

async def _load_active_plan(user_id: int) -> Optional[dict]:
    async with get_db() as db:
        async with db.execute(
            """
            SELECT p.id, p.user_id, p.book_id, p.total_days, p.words_per_day,
                   p.start_date, p.is_active, p.completed_at, p.created_at,
                   b.name AS book_name
            FROM user_study_plans p
            JOIN word_books b ON b.id = p.book_id
            WHERE p.user_id = ? AND p.is_active = 1
            ORDER BY p.created_at DESC
            LIMIT 1
            """,
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
    return dict(row) if row else None


def _plan_to_model(row: dict) -> StudyPlanOut:
    return StudyPlanOut(
        id=row["id"],
        user_id=row["user_id"],
        book_id=row["book_id"],
        book_name=row["book_name"],
        total_days=row["total_days"],
        words_per_day=row["words_per_day"],
        start_date=str(row["start_date"]),
        is_active=bool(row["is_active"]),
        completed_at=str(row["completed_at"]) if row["completed_at"] else None,
        created_at=str(row["created_at"]),
    )


@router.get("/plan")
async def get_plan(user: dict = Depends(get_current_user)):
    plan = await _load_active_plan(int(user["id"]))
    if not plan:
        return {"plan": None}
    return {"plan": _plan_to_model(plan).model_dump()}


@router.post("/plan", response_model=StudyPlanOut)
async def create_plan(
    body: StudyPlanCreate,
    request: Request,
    user: dict = Depends(get_current_user),
) -> StudyPlanOut:
    user_id = int(user["id"])

    if body.words_per_day < 20:
        raise HTTPException(status_code=400, detail="每日学习量不能少于 20 个单词")
    if body.total_days < 1:
        raise HTTPException(status_code=400, detail="学习天数不合法")

    today = today_iso()

    async with get_db() as db:
        async with db.execute(
            "SELECT id, name, word_count FROM word_books WHERE id = ? AND is_active = 1",
            (body.book_id,),
        ) as cur:
            book = await cur.fetchone()
        if not book:
            raise HTTPException(status_code=404, detail="词书不存在或未启用")
        if (book["word_count"] or 0) == 0:
            raise HTTPException(status_code=400, detail="词书暂未导入单词，请联系管理员")

        # Deactivate any other active plans for the same user.
        await db.execute(
            "UPDATE user_study_plans SET is_active = 0 WHERE user_id = ? AND is_active = 1",
            (user_id,),
        )

        # Upsert this plan.
        async with db.execute(
            "SELECT id FROM user_study_plans WHERE user_id = ? AND book_id = ?",
            (user_id, body.book_id),
        ) as cur:
            existing = await cur.fetchone()

        if existing:
            await db.execute(
                """
                UPDATE user_study_plans
                SET total_days = ?, words_per_day = ?, start_date = ?,
                    is_active = 1, completed_at = NULL
                WHERE id = ?
                """,
                (body.total_days, body.words_per_day, today, existing["id"]),
            )
            plan_id = existing["id"]
        else:
            cursor = await db.execute(
                """
                INSERT INTO user_study_plans (user_id, book_id, total_days, words_per_day,
                                              start_date, is_active)
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (user_id, body.book_id, body.total_days, body.words_per_day, today),
            )
            plan_id = cursor.lastrowid

        # Provision study cards for words already in the book.
        await _provision_cards_for_plan(db, user_id, plan_id, body.book_id, body.words_per_day)
        await db.commit()

    plan = await _load_active_plan(user_id)
    if not plan:
        raise HTTPException(status_code=500, detail="计划创建失败")

    # Agent V3: book-selection completion is a cold-start trigger. Best-effort.
    try:
        agent_jobs = getattr(request.app.state, "agent_jobs", None)
        if agent_jobs is not None:
            from datetime import date as _date
            try:
                from zoneinfo import ZoneInfo  # type: ignore
                _tz = ZoneInfo("Asia/Shanghai")
            except Exception:  # pragma: no cover
                from datetime import timedelta as _td, timezone as _tzmod
                _tz = _tzmod(_td(hours=8))
            today_iso = datetime.now(_tz).date().isoformat()
            await agent_jobs.enqueue(
                user_id=user_id,
                plan_date=today_iso,
                priority="instant",
                reason="plan_change",
            )
        else:
            logger.warning(
                "agent_jobs registry missing on create_plan; skipping enqueue user=%s",
                user_id,
            )
    except Exception as exc:
        logger.warning("agent enqueue on plan create failed user=%s: %s", user_id, exc)

    return _plan_to_model(plan)


@router.put("/plan", response_model=StudyPlanOut)
async def update_plan(
    body: StudyPlanUpdate,
    user: dict = Depends(get_current_user),
) -> StudyPlanOut:
    user_id = int(user["id"])

    plan = await _load_active_plan(user_id)
    if not plan:
        raise HTTPException(status_code=404, detail="当前没有学习计划")

    async with get_db() as db:
        await db.execute(
            """
            UPDATE user_study_plans
            SET total_days = ?, words_per_day = ?
            WHERE id = ?
            """,
            (body.total_days, body.words_per_day, plan["id"]),
        )
        await db.commit()

    updated = await _load_active_plan(user_id)
    if not updated:
        raise HTTPException(status_code=500, detail="计划更新失败")
    return _plan_to_model(updated)


async def _provision_cards_for_plan(
    db,
    user_id: int,
    plan_id: int,
    book_id: int,
    words_per_day: int,
) -> None:
    """Populate user_study_cards for every word in the book.

    scheduled_day groups new cards into per-day batches. Existing cards
    (re-running plan setup) are left alone so progress is preserved.
    """
    async with db.execute(
        "SELECT word, order_index FROM word_book_entries "
        "WHERE book_id = ? ORDER BY order_index, id",
        (book_id,),
    ) as cur:
        entries = await cur.fetchall()

    if not entries:
        return

    # Fetch already-existing card words for this plan to avoid duplicates.
    async with db.execute(
        "SELECT word FROM user_study_cards WHERE plan_id = ?",
        (plan_id,),
    ) as cur:
        existing_words = {r["word"] for r in await cur.fetchall()}

    new_index = 0
    for entry in entries:
        word = entry["word"]
        if word in existing_words:
            continue
        scheduled_day = (new_index // max(1, words_per_day)) + 1
        await db.execute(
            """
            INSERT INTO user_study_cards
                (user_id, plan_id, book_id, word, status, ease_factor,
                 interval_days, repetitions, lapses, scheduled_day)
            VALUES (?, ?, ?, ?, 0, 2.5, 0, 0, 0, ?)
            """,
            (user_id, plan_id, book_id, word, scheduled_day),
        )
        new_index += 1

        # Auto-sync to user_words so the article generator can use it too.
        try:
            await db.execute(
                "INSERT OR IGNORE INTO user_words (user_id, word) VALUES (?, ?)",
                (user_id, word),
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.debug("user_words sync failed: %s", exc)


@router.delete("/plan")
async def abandon_plan(user: dict = Depends(get_current_user)):
    user_id = int(user["id"])
    async with get_db() as db:
        await db.execute(
            "UPDATE user_study_plans SET is_active = 0 WHERE user_id = ? AND is_active = 1",
            (user_id,),
        )
        await db.commit()
    return {"success": True}


# ---------------------------------------------------------------------------
# Daily queue
# ---------------------------------------------------------------------------

def _row_to_card(row: dict) -> StudyCardOut:
    return StudyCardOut(
        id=row["id"],
        word=row["word"],
        status=row["status"] or 0,
        ease_factor=float(row["ease_factor"] or 2.5),
        interval_days=row["interval_days"] or 0,
        repetitions=row["repetitions"] or 0,
        last_rating=row["last_rating"],
        next_due_date=str(row["next_due_date"]) if row["next_due_date"] else None,
        is_new=(row["status"] or 0) == 0,
    )


@router.get("/queue", response_model=StudyQueueOut)
async def get_queue(user: dict = Depends(get_current_user)) -> StudyQueueOut:
    user_id = int(user["id"])
    today = today_iso()

    # Best-effort: top up today's new-card pool from the user's word library.
    try:
        from services.study_planner import ensure_today_plan
        await ensure_today_plan(user_id)
    except Exception as exc:
        logger.warning("ensure_today_plan failed for user=%s: %s", user_id, exc)

    plan_row = await _load_active_plan(user_id)
    plan_model = _plan_to_model(plan_row) if plan_row else None
    target_today = plan_row["words_per_day"] if plan_row else 0

    async with get_db() as db:
        review_rows: list = []
        new_rows: list = []
        if plan_row:
            plan_id = plan_row["id"]
            # Cards due today (status > 0, next_due_date <= today).
            async with db.execute(
                """
                SELECT id, word, status, ease_factor, interval_days,
                       repetitions, last_rating, next_due_date
                FROM user_study_cards
                WHERE user_id = ? AND plan_id = ?
                  AND status >= 1
                  AND (next_due_date IS NULL OR next_due_date <= ?)
                ORDER BY next_due_date, id
                LIMIT 100
                """,
                (user_id, plan_id, today),
            ) as cur:
                review_rows = list(await cur.fetchall())

            # New cards: fixed daily quota, independent of review progress.
            # Unfinished new cards remain status=0 and are naturally re-picked
            # tomorrow; they don't accumulate extra quota.
            new_limit = target_today
            async with db.execute(
                """
                SELECT id, word, status, ease_factor, interval_days,
                       repetitions, last_rating, next_due_date
                FROM user_study_cards
                WHERE user_id = ? AND plan_id = ? AND status = 0
                ORDER BY scheduled_day, id
                LIMIT ?
                """,
                (user_id, plan_id, new_limit),
            ) as cur:
                new_rows = list(await cur.fetchall())

            # completed_today = new words learned today (not review cards)
            async with db.execute(
                """
                SELECT COALESCE(new_count, 0) AS c
                FROM user_study_sessions
                WHERE user_id = ? AND session_date = ?
                """,
                (user_id, today),
            ) as cur:
                session_row = await cur.fetchone()
            completed_today = int(session_row["c"]) if session_row else 0
        else:
            completed_today = 0

    return StudyQueueOut(
        plan=plan_model,
        review_cards=[_row_to_card(dict(r)) for r in review_rows],
        new_cards=[_row_to_card(dict(r)) for r in new_rows],
        completed_today=completed_today,
        target_today=target_today,
    )


# ---------------------------------------------------------------------------
# Review submit
# ---------------------------------------------------------------------------

@router.post("/review", response_model=ReviewSubmitResponse)
async def submit_review(
    body: ReviewSubmitRequest,
    user: dict = Depends(get_current_user),
) -> ReviewSubmitResponse:
    user_id = int(user["id"])
    rating = body.rating
    duration = body.duration_seconds or 0
    today = today_iso()
    now = datetime.now(timezone.utc)

    async with get_db() as db:
        async with db.execute(
            """
            SELECT id, user_id, plan_id, word, status, ease_factor,
                   interval_days, repetitions, lapses, last_rating
            FROM user_study_cards
            WHERE id = ? AND user_id = ?
            """,
            (body.card_id, user_id),
        ) as cur:
            row = await cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="单词卡不存在")

        prior_status = row["status"] or 0
        state = CardState(
            status=prior_status,
            ease_factor=float(row["ease_factor"] or 2.5),
            interval_days=row["interval_days"] or 0,
            repetitions=row["repetitions"] or 0,
            lapses=row["lapses"] or 0,
            last_rating=row["last_rating"],
        )
        new_state = compute_next_state(state, rating, now=now)

        await db.execute(
            """
            UPDATE user_study_cards
            SET status = ?, ease_factor = ?, interval_days = ?,
                repetitions = ?, lapses = ?, last_rating = ?,
                next_due_date = ?, last_reviewed_at = ?
            WHERE id = ?
            """,
            (
                new_state.status,
                new_state.ease_factor,
                new_state.interval_days,
                new_state.repetitions,
                new_state.lapses,
                new_state.last_rating,
                new_state.next_due_date,
                new_state.last_reviewed_at,
                body.card_id,
            ),
        )

        # Update / create today's session row.
        is_new_card = prior_status == 0
        known_inc = 1 if rating == 2 else 0
        fuzzy_inc = 1 if rating == 1 else 0
        unknown_inc = 1 if rating == 0 else 0
        new_inc = 1 if is_new_card else 0
        review_inc = 0 if is_new_card else 1

        # Detect first-of-day session-row insertion so we only count
        # study_completed once per day per user.
        async with db.execute(
            "SELECT 1 FROM user_study_sessions WHERE user_id = ? AND session_date = ?",
            (user_id, today),
        ) as cur:
            existing_session = await cur.fetchone()
        first_session_today = existing_session is None

        await db.execute(
            """
            INSERT INTO user_study_sessions
                (user_id, plan_id, session_date, new_count, review_count,
                 known_count, fuzzy_count, unknown_count, duration_seconds)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, session_date) DO UPDATE SET
                new_count = new_count + excluded.new_count,
                review_count = review_count + excluded.review_count,
                known_count = known_count + excluded.known_count,
                fuzzy_count = fuzzy_count + excluded.fuzzy_count,
                unknown_count = unknown_count + excluded.unknown_count,
                duration_seconds = duration_seconds + excluded.duration_seconds
            """,
            (
                user_id,
                row["plan_id"],
                today,
                new_inc,
                review_inc,
                known_inc,
                fuzzy_inc,
                unknown_inc,
                duration,
            ),
        )
        await db.commit()

    # Daily-stats hooks (best-effort).
    if first_session_today:
        try:
            from services import daily_stats
            await daily_stats.incr_stat(user_id, "study_completed")
        except Exception as exc:
            logger.warning("daily_stats study_completed hook failed: %s", exc)

    # Fresh transition into mastered (status=3) — count once per card.
    if prior_status != 3 and new_state.status == 3:
        try:
            from services import daily_stats
            await daily_stats.incr_stat(user_id, "master_count")
        except Exception as exc:
            logger.warning("daily_stats master_count hook failed: %s", exc)

    # Agent V3: append rating event to user_study_events for the
    # EventAggregator/PersonalityProfiler/ReviewPicker pipeline. Best-effort —
    # never break the rating flow.
    try:
        event_type = f"rate_{rating}"
        payload = {
            "prior_status": prior_status,
            "prior_repetitions": int(row["repetitions"] or 0),
            "prior_lapses": int(row["lapses"] or 0),
            "prior_ease_factor": float(row["ease_factor"] or 2.5),
            "card_id": int(body.card_id),
        }
        try:
            payload_json = json.dumps(payload, ensure_ascii=False)
        except (TypeError, ValueError):
            payload_json = None
        async with get_db() as db:
            await db.execute(
                """
                INSERT INTO user_study_events
                    (user_id, plan_date, word, event_type, response_ms, payload)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    today,
                    row["word"],
                    event_type,
                    body.response_ms,
                    payload_json,
                ),
            )
            await db.commit()
    except Exception as exc:
        logger.debug("user_study_events rating insert failed user=%s: %s", user_id, exc)

    # Agent V3: also mark the agent_daily_words row (if any) as completed when
    # the user rates one of today's pushed words. This is what
    # ``daily_agent_words`` task progress reads from.
    try:
        async with get_db() as db:
            await db.execute(
                """
                UPDATE agent_daily_words
                SET completed_at = COALESCE(completed_at, CURRENT_TIMESTAMP)
                WHERE user_id = ? AND plan_date = ? AND word = ?
                """,
                (user_id, today, row["word"]),
            )
            await db.commit()
    except Exception as exc:
        logger.debug("agent_daily_words completed_at bump failed: %s", exc)

    # Trigger task auto-check (study tasks are added in a later phase).
    try:
        from services.tasks import auto_check_and_claim
        await auto_check_and_claim(user_id)
    except Exception as exc:
        logger.debug("auto_check_and_claim failed: %s", exc)

    return ReviewSubmitResponse(
        card_id=body.card_id,
        next_due_date=new_state.next_due_date or today,
        interval_days=new_state.interval_days,
        repetitions=new_state.repetitions,
        status=new_state.status,
    )


# ---------------------------------------------------------------------------
# Card delete
# ---------------------------------------------------------------------------

@router.delete("/cards/{card_id}")
async def delete_card(card_id: int, user: dict = Depends(get_current_user)):
    """Soft-delete: force the card into mastered state instead of removing it.

    Setting interval_days=9999 and mastered_manual=1 keeps the row in the user's
    study set but stops it from ever showing up in the review queue. The SRS
    guard in compute_next_state also refuses to mutate frozen mastered cards.
    """
    user_id = int(user["id"])
    async with get_db() as db:
        cursor = await db.execute(
            """
            UPDATE user_study_cards
               SET status = 3,
                   interval_days = 9999,
                   repetitions = MAX(repetitions, 99),
                   next_due_date = date('now', '+9999 days'),
                   last_rating = 2,
                   last_reviewed_at = datetime('now'),
                   mastered_manual = 1
             WHERE id = ? AND user_id = ?
            """,
            (card_id, user_id),
        )
        await db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="单词卡不存在")
    return {"success": True, "status": "mastered_manual", "updated": cursor.rowcount}


# ---------------------------------------------------------------------------
# Batch card operations
# ---------------------------------------------------------------------------

@router.post("/cards/batch-master")
async def batch_master_cards(
    data: CardBatchOp, user: dict = Depends(get_current_user)
):
    """Mark multiple words as mastered. Creates study cards if they don't exist."""
    user_id = int(user["id"])
    if not data.word_ids:
        return {"updated": 0, "created": 0}

    placeholders = ",".join("?" for _ in data.word_ids)
    async with get_db() as db:
        async with db.execute(
            f"SELECT id, word FROM user_words WHERE user_id = ? AND id IN ({placeholders})",
            (user_id, *data.word_ids),
        ) as cur:
            rows = await cur.fetchall()

        updated = 0
        created = 0
        for row in rows:
            word = row["word"]
            cursor = await db.execute(
                """
                UPDATE user_study_cards
                   SET status = 3,
                       interval_days = 9999,
                       repetitions = MAX(repetitions, 99),
                       next_due_date = date('now', '+9999 days'),
                       last_rating = 2,
                       last_reviewed_at = datetime('now'),
                       mastered_manual = 1
                 WHERE user_id = ? AND word = ?
                """,
                (user_id, word),
            )
            if cursor.rowcount == 0:
                await db.execute(
                    """
                    INSERT INTO user_study_cards
                        (user_id, plan_id, book_id, word, status, ease_factor,
                         interval_days, repetitions, lapses, scheduled_day,
                         next_due_date, last_reviewed_at, last_rating, mastered_manual)
                    VALUES (?, NULL, NULL, ?, 3, 2.5, 9999, 99, 0, 0,
                            date('now', '+9999 days'), datetime('now'), 2, 1)
                    """,
                    (user_id, word),
                )
                created += 1
            else:
                updated += 1
        await db.commit()

    return {"updated": updated, "created": created}


@router.post("/cards/batch-reset")
async def batch_reset_cards(
    data: CardBatchOp, user: dict = Depends(get_current_user)
):
    """Reset mastered words back to new (unlearned) state."""
    user_id = int(user["id"])
    if not data.word_ids:
        return {"updated": 0}

    placeholders = ",".join("?" for _ in data.word_ids)
    async with get_db() as db:
        async with db.execute(
            f"SELECT id, word FROM user_words WHERE user_id = ? AND id IN ({placeholders})",
            (user_id, *data.word_ids),
        ) as cur:
            rows = await cur.fetchall()

        updated = 0
        for row in rows:
            word = row["word"]
            cursor = await db.execute(
                """
                UPDATE user_study_cards
                   SET status = 0,
                       interval_days = 0,
                       repetitions = 0,
                       lapses = 0,
                       mastered_manual = 0,
                       next_due_date = NULL,
                       last_reviewed_at = NULL,
                       last_rating = NULL
                 WHERE user_id = ? AND word = ?
                """,
                (user_id, word),
            )
            updated += cursor.rowcount
        await db.commit()

    return {"updated": updated}


# ---------------------------------------------------------------------------
# Daily quota — controls how many new cards ensure_today_plan tops up
# ---------------------------------------------------------------------------

@router.get("/quota")
async def get_quota(user: dict = Depends(get_current_user)) -> dict:
    from services.study_planner import get_daily_quota
    quota = await get_daily_quota(int(user["id"]))
    return {"daily_quota": quota}


@router.put("/quota")
async def update_quota(
    body: dict,
    user: dict = Depends(get_current_user),
) -> dict:
    raw = body.get("daily_quota")
    if raw is None:
        raise HTTPException(status_code=400, detail="缺少 daily_quota 字段")
    try:
        quota_i = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="daily_quota 必须为整数")
    if quota_i < 1 or quota_i > 500:
        raise HTTPException(status_code=400, detail="daily_quota 必须在 1-500 之间")
    from services.study_planner import set_daily_quota
    saved = await set_daily_quota(int(user["id"]), quota_i)
    return {"daily_quota": saved}


# ---------------------------------------------------------------------------
# Progress / stats
# ---------------------------------------------------------------------------

async def _compute_stats(user_id: int, plan_id: Optional[int]) -> StudyStatsOut:
    today = today_iso()
    async with get_db() as db:
        if plan_id:
            async with db.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 0 THEN 1 ELSE 0 END) AS new_w,
                    SUM(CASE WHEN status = 1 THEN 1 ELSE 0 END) AS learn_w,
                    SUM(CASE WHEN status = 2 THEN 1 ELSE 0 END) AS review_w,
                    SUM(CASE WHEN status = 3 THEN 1 ELSE 0 END) AS master_w
                FROM user_study_cards
                WHERE user_id = ? AND plan_id = ?
                """,
                (user_id, plan_id),
            ) as cur:
                stat_row = await cur.fetchone()
        else:
            stat_row = None

        async with db.execute(
            """
            SELECT
                COUNT(*) AS sessions_total,
                COALESCE(SUM(duration_seconds), 0) AS total_seconds
            FROM user_study_sessions
            WHERE user_id = ?
            """,
            (user_id,),
        ) as cur:
            s_row = await cur.fetchone()

        async with db.execute(
            """
            SELECT new_count + review_count AS done
            FROM user_study_sessions
            WHERE user_id = ? AND session_date = ?
            """,
            (user_id, today),
        ) as cur:
            today_row = await cur.fetchone()

        # Streak: count consecutive days back from today with at least one row.
        async with db.execute(
            """
            SELECT session_date FROM user_study_sessions
            WHERE user_id = ?
            ORDER BY session_date DESC
            LIMIT 365
            """,
            (user_id,),
        ) as cur:
            session_dates = [r["session_date"] for r in await cur.fetchall()]

    streak = 0
    cursor_date = today
    for ds in session_dates:
        if ds == cursor_date:
            streak += 1
            from datetime import date as _date, timedelta as _td
            cursor_date = (_date.fromisoformat(cursor_date) - _td(days=1)).isoformat()
        elif ds < cursor_date:
            break

    target_today = 0
    if plan_id:
        async with get_db() as db:
            async with db.execute(
                "SELECT words_per_day FROM user_study_plans WHERE id = ?",
                (plan_id,),
            ) as cur:
                pr = await cur.fetchone()
                if pr:
                    target_today = pr["words_per_day"] or 0

    return StudyStatsOut(
        total_words=int(stat_row["total"]) if stat_row else 0,
        new_words=int(stat_row["new_w"] or 0) if stat_row else 0,
        learning_words=int(stat_row["learn_w"] or 0) if stat_row else 0,
        review_words=int(stat_row["review_w"] or 0) if stat_row else 0,
        mastered_words=int(stat_row["master_w"] or 0) if stat_row else 0,
        studied_today=int(today_row["done"]) if today_row else 0,
        target_today=target_today,
        streak_days=streak,
        total_sessions=int(s_row["sessions_total"]) if s_row else 0,
        total_minutes=int((s_row["total_seconds"] or 0) // 60) if s_row else 0,
    )


@router.get("/progress", response_model=StudyProgressOut)
async def get_progress(user: dict = Depends(get_current_user)) -> StudyProgressOut:
    user_id = int(user["id"])
    plan_row = await _load_active_plan(user_id)
    plan_id = plan_row["id"] if plan_row else None

    stats = await _compute_stats(user_id, plan_id)

    async with get_db() as db:
        async with db.execute(
            """
            SELECT session_date, new_count, review_count, known_count,
                   fuzzy_count, unknown_count, duration_seconds
            FROM user_study_sessions
            WHERE user_id = ?
            ORDER BY session_date DESC
            LIMIT 14
            """,
            (user_id,),
        ) as cur:
            recent_rows = await cur.fetchall()

    sessions = [
        StudySessionOut(
            session_date=str(r["session_date"]),
            new_count=int(r["new_count"] or 0),
            review_count=int(r["review_count"] or 0),
            known_count=int(r["known_count"] or 0),
            fuzzy_count=int(r["fuzzy_count"] or 0),
            unknown_count=int(r["unknown_count"] or 0),
            duration_seconds=int(r["duration_seconds"] or 0),
        )
        for r in recent_rows
    ]

    return StudyProgressOut(
        plan=_plan_to_model(plan_row) if plan_row else None,
        stats=stats,
        recent_sessions=sessions,
    )
