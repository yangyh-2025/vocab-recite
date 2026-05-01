import io
import logging
import sqlite3
from typing import List, Optional

import openpyxl
from fastapi import APIRouter, Depends, File, UploadFile

from database import get_db
from deps import get_current_user
from models import WordCreate, WordImportResponse
from services.tasks import auto_check_and_grant

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/words", tags=["words"])


async def _safe_auto_check(user_id: int) -> None:
    try:
        await auto_check_and_grant(user_id)
    except Exception as exc:
        logger.warning("auto_check_and_grant failed for user=%s: %s", user_id, exc)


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
