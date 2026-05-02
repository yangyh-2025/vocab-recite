import io
import logging
import sqlite3
from typing import List, Literal, Optional

import openpyxl
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from database import get_db
from deps import get_current_user
from models import WordBatchDelete, WordCreate, WordImportResponse
from services.tasks import auto_check_and_claim

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/words", tags=["words"])


async def _safe_auto_check(user_id: int) -> None:
    try:
        await auto_check_and_claim(user_id)
    except Exception as exc:
        logger.warning("auto_check_and_claim failed for user=%s: %s", user_id, exc)


@router.post("/batch")
async def create_words(data: WordCreate, user: dict = Depends(get_current_user)):
    user_id = user["id"]
    added = []
    skipped = []
    async with get_db() as db:
        for word in data.words:
            word = word.strip().lower()
            if not word:
                continue
            try:
                await db.execute(
                    "INSERT INTO user_words (user_id, word) VALUES (?, ?)",
                    (user_id, word),
                )
                added.append(word)
            except sqlite3.IntegrityError:
                skipped.append(word)
        await db.commit()

    if added:
        await _safe_auto_check(user_id)

    return WordImportResponse(added=len(added), skipped=len(skipped), words=added)


@router.post("/import-excel")
async def import_excel(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
):
    user_id = user["id"]
    content = await file.read()
    wb = openpyxl.load_workbook(io.BytesIO(content))
    ws = wb.active
    words: List[str] = []
    for row in ws.iter_rows(min_row=1, values_only=True):
        if row and row[0]:
            word = str(row[0]).strip().lower()
            if word:
                words.append(word)

    added = []
    skipped = []
    async with get_db() as db:
        for word in words:
            try:
                await db.execute(
                    "INSERT INTO user_words (user_id, word) VALUES (?, ?)",
                    (user_id, word),
                )
                added.append(word)
            except sqlite3.IntegrityError:
                skipped.append(word)
        await db.commit()

    if added:
        await _safe_auto_check(user_id)

    return WordImportResponse(added=len(added), skipped=len(skipped), words=added)


ALLOWED_SORT_COLUMNS = {"id", "word", "gen_count", "created_at"}


@router.get("")
async def list_words(
    search: Optional[str] = None,
    sort: Optional[str] = "id",
    user: dict = Depends(get_current_user),
):
    user_id = user["id"]
    async with get_db() as db:
        query = "SELECT * FROM user_words WHERE user_id = ?"
        params: List = [user_id]
        if search:
            query += " AND word LIKE ?"
            params.append(f"%{search.lower()}%")
        sort_col = sort if sort in ALLOWED_SORT_COLUMNS else "id"
        query += f" ORDER BY {sort_col}"
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]


@router.delete("/{word_id}")
async def delete_word(word_id: int, user: dict = Depends(get_current_user)):
    user_id = user["id"]
    async with get_db() as db:
        await db.execute(
            "DELETE FROM user_words WHERE user_id = ? AND id = ?",
            (user_id, word_id),
        )
        await db.commit()
    return {"success": True}


@router.post("/batch-delete")
async def batch_delete_words(
    data: WordBatchDelete, user: dict = Depends(get_current_user)
):
    user_id = user["id"]
    if not data.word_ids:
        return {"deleted": 0}
    placeholders = ",".join("?" for _ in data.word_ids)
    async with get_db() as db:
        cursor = await db.execute(
            f"DELETE FROM user_words WHERE user_id = ? AND id IN ({placeholders})",
            (user_id, *data.word_ids),
        )
        await db.commit()
    return {"deleted": cursor.rowcount}


# ---------------------------------------------------------------------------
# Categorized listing — review / mastered / new
# ---------------------------------------------------------------------------

@router.get("/by-status")
async def list_words_by_status(
    status: Literal["review", "mastered", "new"] = Query(...),
    page: int = Query(1, ge=1),
    size: int = Query(30, ge=1, le=200),
    user: dict = Depends(get_current_user),
):
    """Paginated listing of the user's words bucketed by SRS status.

    - review:   user_study_cards.status IN (0,1,2) joined to user_words.
    - mastered: user_study_cards.status = 3 (includes mastered_manual).
    - new:      user_words rows with no card OR card.status=0 + last_reviewed_at IS NULL.
    """
    user_id = int(user["id"])
    offset = (page - 1) * size

    if status == "mastered":
        count_sql = (
            "SELECT COUNT(*) AS c "
            "FROM user_words uw "
            "JOIN user_study_cards usc "
            "  ON usc.user_id = uw.user_id AND usc.word = uw.word "
            "WHERE uw.user_id = ? AND usc.status = 3"
        )
        list_sql = (
            "SELECT uw.id AS word_id, uw.word, uw.gen_count, "
            "       usc.status AS srs_status, usc.mastered_manual, "
            "       usc.next_due_date, usc.repetitions, usc.lapses "
            "FROM user_words uw "
            "JOIN user_study_cards usc "
            "  ON usc.user_id = uw.user_id AND usc.word = uw.word "
            "WHERE uw.user_id = ? AND usc.status = 3 "
            "ORDER BY usc.last_reviewed_at DESC, uw.id DESC "
            "LIMIT ? OFFSET ?"
        )
        params_count = (user_id,)
        params_list = (user_id, size, offset)

    elif status == "review":
        count_sql = (
            "SELECT COUNT(*) AS c "
            "FROM user_words uw "
            "JOIN user_study_cards usc "
            "  ON usc.user_id = uw.user_id AND usc.word = uw.word "
            "WHERE uw.user_id = ? AND usc.status IN (0,1,2) "
            "  AND NOT (usc.status = 0 AND usc.last_reviewed_at IS NULL)"
        )
        list_sql = (
            "SELECT uw.id AS word_id, uw.word, uw.gen_count, "
            "       usc.status AS srs_status, usc.mastered_manual, "
            "       usc.next_due_date, usc.repetitions, usc.lapses "
            "FROM user_words uw "
            "JOIN user_study_cards usc "
            "  ON usc.user_id = uw.user_id AND usc.word = uw.word "
            "WHERE uw.user_id = ? AND usc.status IN (0,1,2) "
            "  AND NOT (usc.status = 0 AND usc.last_reviewed_at IS NULL) "
            "ORDER BY (usc.next_due_date IS NULL), usc.next_due_date ASC, uw.id ASC "
            "LIMIT ? OFFSET ?"
        )
        params_count = (user_id,)
        params_list = (user_id, size, offset)

    else:  # 'new'
        count_sql = (
            "SELECT COUNT(*) AS c "
            "FROM user_words uw "
            "WHERE uw.user_id = ? AND ("
            "  NOT EXISTS ("
            "    SELECT 1 FROM user_study_cards usc "
            "    WHERE usc.user_id = uw.user_id AND usc.word = uw.word"
            "  )"
            "  OR EXISTS ("
            "    SELECT 1 FROM user_study_cards usc "
            "    WHERE usc.user_id = uw.user_id AND usc.word = uw.word "
            "      AND usc.status = 0 AND usc.last_reviewed_at IS NULL"
            "  )"
            ")"
        )
        list_sql = (
            "SELECT uw.id AS word_id, uw.word, uw.gen_count, "
            "       NULL AS srs_status, NULL AS mastered_manual, "
            "       NULL AS next_due_date, NULL AS repetitions, NULL AS lapses "
            "FROM user_words uw "
            "WHERE uw.user_id = ? AND ("
            "  NOT EXISTS ("
            "    SELECT 1 FROM user_study_cards usc "
            "    WHERE usc.user_id = uw.user_id AND usc.word = uw.word"
            "  )"
            "  OR EXISTS ("
            "    SELECT 1 FROM user_study_cards usc "
            "    WHERE usc.user_id = uw.user_id AND usc.word = uw.word "
            "      AND usc.status = 0 AND usc.last_reviewed_at IS NULL"
            "  )"
            ") "
            "ORDER BY uw.created_at ASC, uw.id ASC "
            "LIMIT ? OFFSET ?"
        )
        params_count = (user_id,)
        params_list = (user_id, size, offset)

    async with get_db() as db:
        async with db.execute(count_sql, params_count) as cur:
            count_row = await cur.fetchone()
        async with db.execute(list_sql, params_list) as cur:
            rows = await cur.fetchall()

    items = [
        {
            "word_id": int(r["word_id"]),
            "word": r["word"],
            "gen_count": int(r["gen_count"] or 0),
            "srs_status": r["srs_status"],
            "mastered_manual": (
                bool(r["mastered_manual"]) if r["mastered_manual"] is not None else None
            ),
            "next_due_date": r["next_due_date"],
            "repetitions": r["repetitions"],
            "lapses": r["lapses"],
        }
        for r in rows
    ]
    total = int(count_row["c"]) if count_row else 0
    return {"items": items, "total": total, "page": page, "size": size}
